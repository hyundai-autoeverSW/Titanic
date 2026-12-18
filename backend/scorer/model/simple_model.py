"""간이 모형 시제품 (C-02). backend/scorer/MODEL.md 의 계산 순서를 그대로 옮겼다. 파이썬 표준 라이브러리만 쓴다.

    python backend/scorer/model/simple_model.py <요청.json> [--moves 대응안.json] [--plan 생산계획서.csv]

요청은 명세 M3 모양(base_s, level, yard, events). 대응안은 {"moves": [...], "assignments": [...]}.
결과는 명세 6.4 의 summary 와, 숫자가 어디서 왔는지 보는 detail 이다.

아직 줄인 곳은 "줄임:" 으로 적었다.
"""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
SAILING = Path(__file__).resolve().parents[3] / "unreal" / "Content" / "Data" / "sim" / "sailing_plan.csv"   # 읽기만 한다
RANK = {"미국": 0, "유럽": 1, "중동": 2}          # 선적 지역 순서 (yard.py 의 LOAD["order"])
NOT_TARGET = 99                                     # 이번에 싣지 않는 차. 앞을 막으면 옮겨야 한다
FOREVER = 10 ** 12

# 매개변수. 근거는 MODEL.md "매개변수"와 "코어로 잰 값"
PARAMS = dict(
    speed_loaded=2.5, speed_empty=3.0, speed_slot=1.2, pitch=5.6,
    t_fixed=79.0,                                   # 집기, 들기, 돌기, 내리기와 그 밖. calibrate.py 로 맞춤 (2026-12-18, 주갑판 254대의 중앙값)
    exit={"A": (3360.0, -230.0), "B": (3360.0, -230.0), "C": (2930.0, -125.0)},   # 주차장에서 선적 도로로 나가는 곳 (어림)
    home={"B": (3358.0, -156.0), "C": (2278.0, -110.0)},                          # 인계 구역의 로봇 대기 자리 (layout.json)
    road={("A", "S1"): 240.0, ("A", "S2"): 370.0, ("B", "S1"): 240.0, ("B", "S2"): 370.0,
          ("C", "S1"): 430.0, ("C", "S2"): 700.0},                                # 선적 도로 입구에서 배까지 (simulation.md)
    hub_of_lot={"A": "B", "B": "B", "C": "C"},
    # 배 안 층: 채우는 차례대로 (이름, 자리, 같은 배 간격 초, 한 대에 더 걸리는 초).
    # 재원이 경사로 규칙을 푼 코어(feat/dashboard-hud 9da9429)로 잰 값. 고치기 전(배마다 경사로에 한 조)의 값은 MODEL.md
    deck=[("1.7", 156, 30, 0), ("6.7", 144, 17, 20), ("9.2", 144, 17, 60), ("11.7", 144, 16, 100),
          ("14.2", 144, 15, 150), ("16.7", 144, 15, 170), ("19.2", 144, 17, 220), ("21.7", 144, 17, 240),
          ("-3.3", 144, 17, 150), ("-0.8", 144, 17, 50)],
    # 코어에서 선적에 실제로 쓰이는 조 수의 위 한계. 코어 두 실행에 맞추고 세 번째 실행으로 검증 (MODEL.md)
    loaders={"B": 7, "C": 5},
    t_transit={"EV": 503, "F1": 359, "F2": 371, "F3": 302, "F4": 256, "F5": 287},  # 공장을 나와 칸에 서기까지 평균 (측정)
    k_reloc=1.0,                                    # 옮겨 세움에 곱하는 보정 계수 (양쪽 통로를 셈한 뒤 1.0 으로 맞음. MODEL.md)
    t_park_mean=240.0,                              # 주차 한 대에 로봇이 쓰는 시간. 코어 ParkingPairs 의 처음 값
    closed_retrievable=False,                       # 막힌 구역의 차를 기간 중에 꺼낼 수 있는가. 못 꺼낸다 (2026-12-18 재원)
    delay_pushes_followers=False,                   # 출고 지연 때 뒤따르는 차도 밀리는가. 첫 count 대만 늦는다 (2026-12-18 재원)
    load_start_s=None,                              # None 이면 운항 계획의 가장 이른 load_start_s
)


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


class Yard:
    """칸, 줄, 열.
    줄(stack)은 (구역, 열, 들어가는 쪽)이고 안쪽(rows_to_pass 가 큰 칸)부터 찬다. 주차할 때 쓴다.
    열(column)은 (구역, 열)의 칸을 남쪽부터 늘어놓은 것이고 통로가 닿는 끝(S, N)을 안다. 꺼낼 때 쓴다."""

    def __init__(self, data=DATA):
        self.slot = {}
        for r in read_csv(data / "yard_slots.csv"):
            self.slot[r["slot"]] = dict(lot=r["lot"], zone=r["zone"], column=int(r["column"]), row=int(r["row"]),
                                        x=float(r["x_m"]), y=float(r["y_m"]))
        self.order = []
        self.stacks = {}
        self.columns = {}
        for r in sorted(read_csv(data / "yard_access.csv"), key=lambda r: int(r["default_order"])):
            s = self.slot[r["slot"]]
            s["rows"] = int(r["rows_to_pass"])
            s["stack"] = (s["zone"], s["column"], r["aisle_side"])
            self.stacks.setdefault(s["stack"], []).append(r["slot"])
            col = self.columns.setdefault((s["zone"], s["column"]), dict(slots=[], exits=set()))
            col["slots"].append(r["slot"])
            col["exits"].add(r["aisle_side"])
            self.order.append(r["slot"])
        for k in self.stacks:
            self.stacks[k].sort(key=lambda sl: -self.slot[sl]["rows"])      # 안쪽부터
        for col in self.columns.values():
            col["slots"].sort(key=lambda sl: self.slot[sl]["row"])          # 남쪽부터

    def deeper(self, slot):
        s = self.slot[slot]
        return [x for x in self.stacks[s["stack"]] if self.slot[x]["rows"] > s["rows"]]

    def nearer(self, slot):
        s = self.slot[slot]
        return [x for x in self.stacks[s["stack"]] if self.slot[x]["rows"] < s["rows"]]


# ---------------------------------------------------------------- 이벤트 (기간이 있다)

def window(e):
    start = e.get("start_s", 0)
    dur = e.get("duration_s")
    return start, (start + dur if dur is not None else FOREVER)


def closures(yard, events, extra):
    """ZONE_CLOSED: 구역의 열을 열 번호 차례로 amount 비율만큼, start_s 부터 duration_s 동안 막는다 (backend.md).
    yard.closed_slots 는 이벤트 전부터 막힌 칸으로 보고 계속 막는다."""
    out = [(set(extra or []), 0, FOREVER)] if extra else []
    for e in events:
        if e.get("type") == "ZONE_CLOSED":
            cols = sorted({s["column"] for s in yard.slot.values() if s["zone"] == e["target"]})
            shut = set(cols[:math.ceil(e.get("amount", 1) * len(cols))])
            out.append(({k for k, s in yard.slot.items() if s["zone"] == e["target"] and s["column"] in shut}, *window(e)))
    return out


def closed_at(closes, t):
    out = set()
    for slots, a, b in closes:
        if a <= t < b:
            out |= slots
    return out


def faults(events):
    """AMR_FAULT: (인계 구역, 시작, 끝) 목록. AMR-B17 → B. yard.robots 는 이벤트 전의 조 수로 본다 (PR #4 제안)."""
    out = []
    for e in events:
        if e.get("type") == "AMR_FAULT":
            for t in e.get("targets", []):
                out.append((t.split("-")[1][0], *window(e)))
    return out


def robots_at(robots, fault_list, hub, t):
    return max(1, robots.get(hub, 0) - sum(1 for h, a, b in fault_list if h == hub and a <= t < b))


def reserve(n, every):
    """선적 중에도 주차에 남기는 조. 코어의 ParkingPairs 와 같은 식: max(min(8, 전체/2), 주차 시간 / 입고 간격 × 1.5).
    every 는 이 구역으로 차가 들어오는 간격(초). 들어오는 차가 없으면 아래 한계만."""
    floor = max(1, min(8, n // 2))
    if not every:
        return floor
    return max(floor, min(n - 1, math.ceil(PARAMS["t_park_mean"] / max(every, 1.0) * 1.5)))


def finish(start, work, hub, robots, fault_list, every, cap=None):
    """work(로봇 초)만큼의 일을, 시각에 따라 바뀌는 선적 조 수로 끝내는 시각."""
    cuts = sorted({t for _, a, b in fault_list for t in (a, b) if t > start} | {FOREVER})
    t, left = start, work
    for nxt in cuts:
        n = robots_at(robots, fault_list, hub, t)
        k = max(1, n - reserve(n, every))
        k = min(k, cap) if cap else k                 # 코어에서 선적에 실제로 쓰이는 조 수의 위 한계 (MODEL.md)
        if left <= k * (nxt - t):
            return t + left / k
        left -= k * (nxt - t)
        t = nxt
    return t


# ---------------------------------------------------------------- 시간

def job_time(yard, slot, ship, deck_extra, p):
    """로봇 한 조가 칸의 차를 배에 싣고 대기 자리로 돌아오기까지 (MODEL.md 의 t_load 에 돌아오는 길을 더함)."""
    s = yard.slot[slot]
    ex, ey = p["exit"][s["lot"]]
    hx, hy = p["home"][p["hub_of_lot"][s["lot"]]]
    road = p["road"][(s["lot"], ship)]
    out = p["t_fixed"] + p["pitch"] * (s["rows"] + 1) / p["speed_slot"] + (abs(s["x"] - ex) + abs(s["y"] - ey) + road) / p["speed_loaded"] + deck_extra
    back = (road + abs(ex - hx) + abs(ey - hy)) / p["speed_empty"] + deck_extra * 0.8
    return out + back


def move_time(yard, a, b, p):
    """칸 a 의 차를 칸 b 로 옮기고 대기 자리로 돌아오기까지 (amr_work_s 와 옮겨 세움 한 번)."""
    sa, sb = yard.slot[a], yard.slot[b]
    hx, hy = p["home"][p["hub_of_lot"][sa["lot"]]]
    go = (abs(hx - sa["x"]) + abs(hy - sa["y"])) / p["speed_empty"]
    carry = (abs(sa["x"] - sb["x"]) + abs(sa["y"] - sb["y"])) / p["speed_loaded"]
    back = (abs(sb["x"] - hx) + abs(sb["y"] - hy)) / p["speed_empty"]
    return p["t_fixed"] + p["pitch"] * (sa["rows"] + sb["rows"] + 2) / p["speed_slot"] + go + carry + back


def deck_level(deck, pos):
    """배 안 pos 번째 자리(0부터)가 들어가는 층. 채우는 차례는 주갑판, 위층, 아래 두 층 (simulation.md)."""
    for level in deck:
        if pos < level[1]:
            return level
        pos -= level[1]
    return deck[-1]


# ---------------------------------------------------------------- 옮겨 세움

def relocations_in(yard, occ, rank_of):
    """열마다 지역 차례대로 꺼내며 옮겨 세울 차를 센다. 통로가 양쪽인 열은 더 늦은 차가 덜 막은 쪽으로 꺼낸다(코어의 PlanNext).
    같은 지역 차가 앞을 막으면 그 차를 먼저 싣는다(옮기지 않음). 옮긴 차는 다시 막지 않는 곳으로 간다고 본다.
    결과: [(칸, 그 차를 옮기게 만든 차의 지역 차례)]"""
    out = []
    for col in yard.columns.values():
        line = col["slots"]
        rank = [rank_of(occ[sl]) if sl in occ else None for sl in line]
        if all(r is None for r in rank):
            continue
        gone = [r is None for r in rank]
        for r, i in sorted((r, i) for i, r in enumerate(rank) if r is not None and r != NOT_TARGET):
            if gone[i]:
                continue
            best = None
            for side in sorted(col["exits"]):          # 막은 차 수가 같으면 북쪽(N)을 먼저. 실행마다 같은 답이 나오게
                ahead = [j for j in (range(0, i) if side == "S" else range(i + 1, len(line))) if not gone[j]]
                later = [j for j in ahead if rank[j] > r]
                if best is None or len(later) < len(best[1]):
                    best = (ahead, later)
            ahead, later = best
            for j in ahead:
                if rank[j] > r:
                    out.append((line[j], r))
                gone[j] = True                      # 늦은 차는 옮기고, 같은 지역 차는 먼저 싣는다
            gone[i] = True
    return out


# ---------------------------------------------------------------- 계산

def evaluate(req, plan=None, moves=(), assignments=(), yard=None, params=None):
    p = dict(PARAMS, **(params or {}))
    yard = yard or Yard()
    base = req["base_s"]
    y = req["yard"]
    events = req.get("events", [])
    occ = {s["slot"]: s["vin"] for s in y.get("slots", []) if s.get("state") != "empty"}
    unknown = sorted(s for s in occ if s not in yard.slot)                 # 칸 목록에 없는 칸은 빼고 계산한다
    for s in unknown:
        del occ[s]
    veh = {v["vin"]: dict(v) for v in y.get("vehicles", [])}
    where = {vin: slot for slot, vin in occ.items()}
    closes = closures(yard, events, y.get("closed_slots"))
    fault_list = faults(events)
    robots = dict(y.get("robots", {"B": 28, "C": 16}))
    ships = {s["ship"]: dict(s) for s in y.get("ships", [])}
    sailing = {r["ship"]: r for r in read_csv(SAILING)} if SAILING.exists() else {}
    for k, r in sailing.items():                    # yard.ships 가 없거나 load_start_s 가 빠졌으면 운항 계획에서 채운다
        s = ships.setdefault(k, dict(ship=k, departure_s=int(float(r["departure_s"])), capacity=int(r["capacity"]), loaded=0))
        s.setdefault("load_start_s", int(float(r["load_start_s"])))
    detail = {"unknown_slots": unknown, "faults": len(fault_list), "closures": [len(c[0]) for c in closes]}

    # 3. 재배치 검사 (기준 시각에 바로 한다고 본다). Unreal 이 건너뛰는 조건과 같다 (api.md, backend.md)
    def fillable(slot, t):
        return (slot in yard.slot and slot not in occ and slot not in closed_at(closes, t)
                and all(d in occ for d in yard.deeper(slot)))

    blocked = moved = 0
    amr_work = 0.0
    for m in sorted(moves, key=lambda m: m.get("order", 0)):
        a, b, vin = m.get("from_slot"), m.get("to_slot"), m.get("vin")
        ok = (a in yard.slot and b in yard.slot and occ.get(a) == vin and veh.get(vin, {}).get("state") == "PARKED"
              and yard.slot[a]["lot"] == yard.slot[b]["lot"] and all(n not in occ for n in yard.nearer(a)) and fillable(b, base)
              and (p["closed_retrievable"] or a not in closed_at(closes, base)))        # 막힌 칸의 차는 꺼낼 수 없다
        if not ok:
            blocked += 1
            continue
        amr_work += move_time(yard, a, b, p)
        del occ[a]
        occ[b] = vin
        where[vin] = b
        moved += 1
    assign = {}
    for a in assignments:
        assign[a.get("vin") or a.get("seq")] = a["slot"]

    # 4. 앞으로 나올 차. 출고 시각(지연 반영) + 이동 시간에 칸에 선다
    load_start = p["load_start_s"] if p["load_start_s"] is not None else min((s.get("load_start_s", base) for s in ships.values()), default=base)
    load_start = max(load_start, base)
    delays = [e for e in events if e.get("type") == "DELIVERY_DELAY"]
    left = [e["count"] for e in delays]             # 요청은 고치지 않는다 (단계마다 같은 요청으로 부른다)
    push = {}                                       # 공장 -> 뒤따르는 차가 밀리는 초 (delay_pushes_followers)
    arrivals = []
    for r in (plan or []):
        seq = int(r["seq"])
        if seq < y.get("next_seq", 0):
            continue
        off = int(r["plan_off_s"]) + push.get(r["factory"], 0)
        for i, e in enumerate(delays):
            if r["factory"] == e["target"] and off >= e["start_s"] and left[i] > 0:
                off += e["delay_s"]
                left[i] -= 1
                if left[i] == 0 and p["delay_pushes_followers"]:
                    push[r["factory"]] = push.get(r["factory"], 0) + e["delay_s"]
        arrivals.append((off + p["t_transit"].get(r["factory"], 400), seq, r))
    arrivals.sort(key=lambda a: a[0])
    pointer = 0
    incoming = 0
    for t, seq, r in arrivals:
        if t > load_start:
            break
        slot = assign.get(r["vin"]) or assign.get(seq)
        if slot is not None and not fillable(slot, t):
            blocked += 1
            slot = None
        if slot is None:                            # 기본 채움 차례. 막힌 칸은 건너뛰고, 열리면 다시 쓴다
            while pointer < len(yard.order) and yard.order[pointer] in occ:
                pointer += 1                        # 찬 칸은 다시 볼 필요가 없다
            shut = closed_at(closes, t)
            k = pointer
            while k < len(yard.order) and not (yard.order[k] not in occ and yard.order[k] not in shut
                                                and all(d in occ for d in yard.deeper(yard.order[k]))):
                k += 1
            if k == len(yard.order):
                break
            slot = yard.order[k]
        occ[slot] = r["vin"]
        where[r["vin"]] = slot
        veh[r["vin"]] = dict(vin=r["vin"], seq=seq, region=r["region"], ship=r["ship"], state="PARKED")
        incoming += 1
    # 선적 중에 들어오는 차의 간격 (주차에 남기는 조를 정한다). 줄임: 두 구역에 로봇 수 비율로 나눈다
    later = [t for t, _, _ in arrivals if load_start < t <= load_start + 6 * 3600]
    rate = len(later) / (6 * 3600)
    total = sum(robots.values()) or 1
    every = {h: (1.0 / (rate * n / total) if rate else 0.0) for h, n in robots.items()}
    detail.update(load_start_s=load_start, incoming=incoming, parked_at_load=len(occ),
                  reserve={h: reserve(n, every[h]) for h, n in robots.items()})

    # 5. 선적 대상과 배. 차의 배가 차면 다른 배로 (코어와 같음). 두 배에 다 못 실으면 이번 대상이 아니다
    room = {k: s["capacity"] - s.get("loaded", 0) for k, s in ships.items()}
    deck_pos = {k: s.get("loaded", 0) for k, s in ships.items()}
    cars = sorted(occ.values(), key=lambda v: (RANK.get(veh.get(v, {}).get("region"), NOT_TARGET), veh.get(v, {}).get("seq", 0)))
    target = {}
    for v in cars:
        info = veh.get(v, {})
        rank = RANK.get(info.get("region"), NOT_TARGET)
        want = info.get("ship") or "S2"
        ship = want if room.get(want, 0) > 0 else next((k for k in room if room[k] > 0), None)
        if ship is None or rank == NOT_TARGET:
            continue
        room[ship] -= 1
        target[v] = (rank, ship)
    detail["targets"] = len(target)

    # 6. 옮겨 세움
    moved_out = relocations_in(yard, occ, lambda v: target.get(v, (NOT_TARGET, None))[0])
    reloc_time = {}
    for sl, r in moved_out:
        key = (p["hub_of_lot"][yard.slot[sl]["lot"]], r)
        reloc_time[key] = reloc_time.get(key, 0.0) + move_time(yard, sl, sl, p)
    shut_now = closed_at(closes, load_start)
    out_of_order = 0                                # 줄임: 옮길 빈 칸이 모자라는 경우만 센다
    for lot in "ABC":
        need = sum(1 for sl, _ in moved_out if yard.slot[sl]["lot"] == lot)
        free = sum(1 for k, s in yard.slot.items() if s["lot"] == lot and k not in occ and k not in shut_now)
        out_of_order += max(0, need - free)

    # 7. 시간. 지역마다 max(인계 구역별 로봇 시간, 배별 경사로 시간)을 더한다
    clock = load_start
    done = {}
    phases = []
    for rank in sorted({r for r, _ in target.values()}):
        hub_work, ramp = {}, {}
        waits = 0.0                                 # 막힌 칸의 차를 꺼낼 수 없으면 그 구역이 열릴 때까지
        for v, (r, ship) in target.items():
            if r != rank:
                continue
            level = deck_level(p["deck"], deck_pos[ship])
            deck_pos[ship] += 1
            ramp[ship] = ramp.get(ship, 0.0) + level[2]
            hub = p["hub_of_lot"][yard.slot[where[v]]["lot"]]
            hub_work[hub] = hub_work.get(hub, 0.0) + job_time(yard, where[v], ship, level[3], p)
            if not p["closed_retrievable"]:
                for slots, a, b in closes:
                    if where[v] in slots and a <= clock < b:
                        waits = max(waits, b - clock)
        for (hub, r), t in reloc_time.items():
            if r == rank:
                hub_work[hub] = hub_work.get(hub, 0.0) + t * p["k_reloc"]
        hub_time = {h: finish(clock, w, h, robots, fault_list, every.get(h, 0.0), p.get("loaders", {}).get(h)) - clock
                    for h, w in hub_work.items()}
        span = max(list(hub_time.values()) + list(ramp.values()) + [waits])
        phases.append(dict(rank=rank, start_s=round(clock), hub_s={h: round(t) for h, t in hub_time.items()},
                           ramp_s={s: round(t) for s, t in ramp.items()}, wait_s=round(waits)))
        for ship in ramp:
            done[ship] = clock + max(ramp[ship], max(hub_time.values(), default=0.0), waits)
        clock += span
    detail["phases"] = phases
    detail["done_s"] = {k: round(t) for k, t in done.items()}            # 배마다 마지막 대상 차가 실린 시각

    summary = dict(
        relocations=round(len(moved_out) * p["k_reloc"]),
        out_of_order=out_of_order,
        blocked=blocked,
        load_time_s=round(clock - base),            # base_s 부터 마지막 대상 차가 실리기까지 (PR #4 에 제안한 정의)
        exit_wait_avg_s=None,
        exit_wait_max_s=None,
        departures=sum(1 for k, s in ships.items() if deck_pos.get(k, 0) >= s["capacity"]),
        moved=moved,
        ships=[dict(ship=k, planned_s=s["departure_s"], expected_s=round(max(done.get(k, base), s["departure_s"])),
                    on_time=done.get(k, base) <= s["departure_s"]) for k, s in sorted(ships.items())],
        amr_work_s=round(amr_work),
        amr_distance_m=None,
    )
    return summary, detail


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("request")
    ap.add_argument("--moves", help='{"moves": [...], "assignments": [...]}')
    ap.add_argument("--plan", default=str(DATA / "demo" / "production_plan.csv"))
    args = ap.parse_args()
    req = json.loads(Path(args.request).read_text(encoding="utf-8"))
    act = json.loads(Path(args.moves).read_text(encoding="utf-8")) if args.moves else {}
    plan = read_csv(args.plan) if args.plan and Path(args.plan).exists() else None
    summary, detail = evaluate(req, plan, act.get("moves", []), act.get("assignments", []))
    json.dump(dict(level=req.get("level"), summary=summary, detail=detail), sys.stdout, ensure_ascii=False, indent=1)
    print()


if __name__ == "__main__":
    main()
