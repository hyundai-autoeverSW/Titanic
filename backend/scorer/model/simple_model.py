"""간이 모형 시제품 (C-02). backend/scorer/MODEL.md 의 계산 순서를 그대로 옮겼다. 파이썬 표준 라이브러리만 쓴다.

    python backend/scorer/model/simple_model.py <요청.json> [--moves 대응안.json] [--plan 생산계획서.csv]

요청은 명세 M3 모양(base_s, level, yard, events). 대응안은 {"moves": [...], "assignments": [...]}.
결과는 명세 6.4 의 summary 와, 숫자가 어디서 왔는지 보는 detail 이다.

시제품이라 계산 서버의 언어가 정해지면 옮긴다. 줄인 곳은 "줄임:" 으로 적었다.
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

# 매개변수. 근거는 MODEL.md "매개변수"와 "코어로 잰 값"
PARAMS = dict(
    speed_loaded=2.5, speed_empty=3.0, speed_slot=1.2, pitch=5.6,
    t_fixed=79.0,                                   # 집기, 들기, 돌기, 내리기와 그 밖. calibrate.py 로 맞춤 (2026-12-18, 주갑판 254대의 중앙값)
    exit={"A": (3360.0, -230.0), "B": (3360.0, -230.0), "C": (2930.0, -125.0)},   # 주차장에서 선적 도로로 나가는 곳 (어림)
    home={"B": (3358.0, -156.0), "C": (2278.0, -110.0)},                          # 인계 구역의 로봇 대기 자리 (layout.json)
    road={("A", "S1"): 240.0, ("A", "S2"): 370.0, ("B", "S1"): 240.0, ("B", "S2"): 370.0,
          ("C", "S1"): 430.0, ("C", "S2"): 700.0},                                # 선적 도로 입구에서 배까지 (simulation.md)
    hub_of_lot={"A": "B", "B": "B", "C": "C"},
    # 배 안 층: 채우는 차례대로 (이름, 자리, 같은 배 간격 초, 한 대에 더 걸리는 초). 간격과 더 걸리는 시간은 코어로 잰 값
    deck=[("1.7", 156, 30, 0), ("6.7", 144, 250, 60), ("9.2", 144, 310, 100), ("11.7", 144, 475, 150),
          ("14.2", 144, 494, 110), ("16.7", 144, 650, 250), ("19.2", 144, 880, 450), ("21.7", 144, 950, 500),
          ("-3.3", 144, 510, 250), ("-0.8", 144, 585, 300)],
    t_transit={"EV": 503, "F1": 359, "F2": 371, "F3": 302, "F4": 256, "F5": 287},  # 공장을 나와 칸에 서기까지 평균 (측정)
    k_reloc=0.8,                                    # 옮겨 세움에 곱하는 보정 계수. 코어 285번 / 모형 358번 (2026-12-18). 코어는 통로가 양쪽인 열에서 덜 막힌 쪽으로 꺼낸다
    closed_retrievable=True,                        # 막힌 구역의 차를 꺼낼 수 있는가 (MODEL.md Q2)
    load_start_s=None,                              # None 이면 운항 계획의 가장 이른 load_start_s (Q1)
)


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


class Yard:
    """칸과 줄. 줄은 (구역, 열, 들어가는 쪽)이고, 안쪽(rows_to_pass 가 큰 칸)부터 찬다."""

    def __init__(self, data=DATA):
        self.slot = {}
        for r in read_csv(data / "yard_slots.csv"):
            self.slot[r["slot"]] = dict(lot=r["lot"], zone=r["zone"], column=int(r["column"]), x=float(r["x_m"]), y=float(r["y_m"]))
        self.order = []
        self.stacks = {}
        for r in sorted(read_csv(data / "yard_access.csv"), key=lambda r: int(r["default_order"])):
            s = self.slot[r["slot"]]
            s["rows"] = int(r["rows_to_pass"])
            s["stack"] = (s["zone"], s["column"], r["aisle_side"])
            self.stacks.setdefault(s["stack"], []).append(r["slot"])
            self.order.append(r["slot"])
        for k in self.stacks:
            self.stacks[k].sort(key=lambda sl: -self.slot[sl]["rows"])      # 안쪽부터

    def deeper(self, slot):
        s = self.slot[slot]
        return [x for x in self.stacks[s["stack"]] if self.slot[x]["rows"] > s["rows"]]

    def nearer(self, slot):
        s = self.slot[slot]
        return [x for x in self.stacks[s["stack"]] if self.slot[x]["rows"] < s["rows"]]


def closed_slots(yard, events, extra):
    """ZONE_CLOSED: 구역의 열을 열 번호 차례로 amount 비율만큼 막는다 (backend.md). 줄임: 기간과 상관없이 계산 내내 막는다."""
    closed = set(extra or [])
    for e in events:
        if e.get("type") == "ZONE_CLOSED":
            cols = sorted({s["column"] for s in yard.slot.values() if s["zone"] == e["target"]})
            shut = set(cols[:math.ceil(e.get("amount", 1) * len(cols))])
            closed |= {k for k, s in yard.slot.items() if s["zone"] == e["target"] and s["column"] in shut}
    return closed


def robots_after(robots, events):
    """AMR_FAULT: 고장 난 조를 그 인계 구역에서 뺀다 (AMR-B17 → B). 줄임: 기간과 상관없이 계산 내내 뺀다."""
    out = dict(robots)
    for e in events:
        if e.get("type") == "AMR_FAULT":
            for t in e.get("targets", []):
                hub = t.split("-")[1][0]
                out[hub] = max(1, out.get(hub, 0) - 1)
    return out


def reserve(n):
    """선적 중에도 주차에 남기는 조. 코어의 ParkingPairs 의 아래 한계 max(1, min(8, 전체/2)). 줄임: 입고 간격으로 늘리는 부분은 뺐다."""
    return max(1, min(8, n // 2))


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
    closed = closed_slots(yard, events, y.get("closed_slots"))
    robots = robots_after(y.get("robots", {"B": 28, "C": 16}), events)
    ships = {s["ship"]: dict(s) for s in y.get("ships", [])}
    sailing = {r["ship"]: r for r in read_csv(SAILING)} if SAILING.exists() else {}
    for k, r in sailing.items():                    # yard.ships 가 없거나 load_start_s 가 빠졌으면 운항 계획에서 채운다
        s = ships.setdefault(k, dict(ship=k, departure_s=int(float(r["departure_s"])), capacity=int(r["capacity"]), loaded=0))
        s.setdefault("load_start_s", int(float(r["load_start_s"])))
    detail = {"closed_slots": len(closed), "robots": robots, "unknown_slots": unknown}

    # 3. 재배치 검사. Unreal 이 건너뛰는 조건과 같다 (api.md, backend.md)
    def fillable(slot):
        return slot in yard.slot and slot not in occ and slot not in closed and all(d in occ for d in yard.deeper(slot))

    blocked = moved = 0
    amr_work = 0.0
    for m in sorted(moves, key=lambda m: m.get("order", 0)):
        a, b, vin = m.get("from_slot"), m.get("to_slot"), m.get("vin")
        ok = (a in yard.slot and b in yard.slot and occ.get(a) == vin and veh.get(vin, {}).get("state") == "PARKED"
              and yard.slot[a]["lot"] == yard.slot[b]["lot"] and all(n not in occ for n in yard.nearer(a)) and fillable(b))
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

    # 4. 선적 시작까지 들어오는 차. 배정이 있으면 그 칸, 없으면 기본 채움 차례
    load_start = p["load_start_s"] if p["load_start_s"] is not None else min((s.get("load_start_s", base) for s in ships.values()), default=base)
    load_start = max(load_start, base)
    delays = [e for e in events if e.get("type") == "DELIVERY_DELAY"]
    left = [e["count"] for e in delays]             # 요청은 고치지 않는다 (단계마다 같은 요청으로 부른다)
    pointer = 0
    incoming = 0
    for r in (plan or []):
        seq = int(r["seq"])
        if seq < y.get("next_seq", 0):
            continue
        off = int(r["plan_off_s"])
        for i, e in enumerate(delays):              # 줄임: start_s 뒤 그 공장의 첫 count 대만 늦춘다 (Q3)
            if r["factory"] == e["target"] and off >= e["start_s"] and left[i] > 0:
                off += e["delay_s"]
                left[i] -= 1
        if off + p["t_transit"].get(r["factory"], 400) > load_start:
            continue
        slot = assign.get(r["vin"]) or assign.get(seq)
        if slot is not None and not fillable(slot):
            blocked += 1
            slot = None
        if slot is None:
            while pointer < len(yard.order) and not fillable(yard.order[pointer]):
                pointer += 1
            if pointer == len(yard.order):
                break
            slot = yard.order[pointer]
        occ[slot] = r["vin"]
        where[r["vin"]] = slot
        veh[r["vin"]] = dict(vin=r["vin"], seq=seq, region=r["region"], ship=r["ship"], state="PARKED")
        incoming += 1
    detail.update(load_start_s=load_start, incoming=incoming, parked_at_load=len(occ))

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

    # 6. 옮겨 세움: 실을 차례가 더 늦은(또는 싣지 않는) 차가 더 이른 차의 앞을 막으면 한 번 옮긴다 (아래 한계)
    reloc_by = {}                                   # (인계 구역, 지역 차례) -> 옮겨 세움 횟수
    reloc_time = {}
    relocations = 0
    for stack, slots in yard.stacks.items():
        line = [(sl, target.get(occ[sl], (NOT_TARGET, None))[0]) for sl in slots if sl in occ]    # 안쪽부터
        best = NOT_TARGET + 1
        for sl, rank in line:                       # 안쪽에서 통로 쪽으로 가며, 뒤에 더 이른 차가 있는 차를 센다
            if best < rank:
                hub = p["hub_of_lot"][yard.slot[sl]["lot"]]
                key = (hub, best)                   # 그 이른 차를 꺼낼 때 옮긴다
                reloc_by[key] = reloc_by.get(key, 0) + 1
                reloc_time[key] = reloc_time.get(key, 0.0) + move_time(yard, sl, sl, p)
                relocations += 1
            best = min(best, rank)
    free = {lot: sum(1 for k, s in yard.slot.items() if s["lot"] == lot and k not in occ and k not in closed) for lot in "ABC"}
    out_of_order = 0                                # 줄임: 옮길 빈 칸이 모자라는 경우만 센다
    detail["free_slots"] = free

    # 7. 시간. 지역마다 max(인계 구역별 로봇 시간, 배별 경사로 시간)을 더한다
    clock = load_start
    done = {}
    phases = []
    for rank in sorted({r for r, _ in target.values()}):
        hub_work = {}
        ramp = {}
        for v, (r, ship) in target.items():
            if r != rank:
                continue
            level = deck_level(p["deck"], deck_pos[ship])
            deck_pos[ship] += 1
            ramp[ship] = ramp.get(ship, 0.0) + level[2]
            hub = p["hub_of_lot"][yard.slot[where[v]]["lot"]]
            hub_work[hub] = hub_work.get(hub, 0.0) + job_time(yard, where[v], ship, level[3], p)
        for (hub, r), t in reloc_time.items():
            if r == rank:
                hub_work[hub] = hub_work.get(hub, 0.0) + t * p["k_reloc"]
        hub_time = {h: w / max(1, robots.get(h, 1) - reserve(robots.get(h, 1))) for h, w in hub_work.items()}
        span = max(list(hub_time.values()) + list(ramp.values()) + [0.0])
        phases.append(dict(rank=rank, start_s=round(clock), hub_s={h: round(t) for h, t in hub_time.items()}, ramp_s={s: round(t) for s, t in ramp.items()}))
        for ship in ramp:
            done[ship] = clock + max(ramp[ship], max(hub_time.values(), default=0.0))
        clock += span
    detail["phases"] = phases
    detail["done_s"] = {k: round(t) for k, t in done.items()}            # 배마다 마지막 대상 차가 실린 시각

    summary = dict(
        relocations=round(relocations * p["k_reloc"]),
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


def deck_level(deck, pos):
    """배 안 pos 번째 자리(0부터)가 들어가는 층. 채우는 차례는 주갑판, 위층, 아래 두 층 (simulation.md)."""
    for level in deck:
        if pos < level[1]:
            return level
        pos -= level[1]
    return deck[-1]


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
