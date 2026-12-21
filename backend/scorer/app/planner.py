"""대응안 생성 (C-01, 연창). v3: 실을 차례가 막히는 기간에 걸리는 차만 미리 빼고, 무대응보다 나빠지지 않게 줄인다.

계산 서버는 단계마다 이 함수로 재배치 목록을 받고, 간이 모형(model/simple_model.py, C-02)으로 그 결과를 어림한다.

    propose(req, yard) -> (moves, assignments)

- req: M3 를 dict 로 푼 것 (base_s, level, yard, events). 값이 없는 칸은 빠져 있다
- yard: simple_model.Yard. 여러 요청이 같이 쓰므로 고치지 않는다
- moves: [{"vin", "from_slot", "to_slot", "order"}]  이미 서 있는 차를 옮긴다 (명세 6.3)
- assignments: [{"vin" 또는 "seq", "slot"}]          아직 주차하지 않은 차가 설 칸 (명세 6.3)

실을 차례 어림: 무대응을 간이 모형으로 한 번 돌려 배마다 선적 시작과 다 실린 시각을 얻고, 그 배의 차를
(지역 차례, seq) 차례로 그 사이에 고르게 놓는다. 배가 정해지지 않은 차(ship 빈 글자)는 다음에 떠날 배의 차로 본다.
갇힘: 차가 선 칸이 막히는 동안(앞뒤 TRAP_MARGIN_S 여유)에 그 차를 실을 차례가 오면 갇힌다고 본다.
막힘이 그 차를 싣기 전에 끝나거나 실은 뒤에 시작하면 옮기지 않는다 (옮기면 선적과 같은 로봇 시간을 쓴다).

단계:
- SMALL : 갇힐 차 가운데 다음에 떠날 배의 차를 미리 빼고, 그 배의 새 차가 갇힐 칸에 서지 않게 배정한다
- MEDIUM: 갇힐 차 모두를 미리 빼고, 폐쇄 전에 들어오는 차 모두가 갇힐 칸에 서지 않게 배정한다.
          막힐 칸에 오는 중(reserved)인 차도 다른 칸을 준다
- LARGE : MEDIUM 에 더해, 같은 주차장에서 선적 때 앞을 막을 차를 미리 옮겨 본다
- 단계마다 옮길 차를 실을 차례가 이른 것부터 전부, 1/2, 0(배정만) 으로 줄여 간이 모형으로 돌리고
  (늦는 배 수, 선적 시간, 옮긴 대수)가 가장 작은 안을 낸다. 무대응보다 나쁘면 빈 목록을 낸다
- 기준 시각에 이미 막힌 칸의 차는 꺼낼 수 없다(closed_retrievable 거짓, 재원과 정함). 그 차는 옮기지 않는다
- AMR_FAULT, DELIVERY_DELAY 는 아직 옮기는 차가 없다

재배치가 지키는 조건 (api.md "재배치가 지켜야 할 조건", 간이 모형의 검사와 같음):
- 같은 주차장 안에서만 옮긴다
- 통로 쪽에 차가 있으면 그 차를 먼저 옮긴다 (작은 order). 오는 중인 차가 막고 있으면 그 차는 옮기지 않는다
- 받는 칸은 비어 있고, 언제든 막히지 않고, 안쪽 칸이 모두 찼다
- 받는 칸은 아직 비울 차가 남은 줄에는 두지 않는다 (다시 막지 않게)

받는 칸 고르기: 같은 줄 안쪽의 더 먼저 실릴 차를 새로 막는 수가 가장 적은 칸, 같으면 그 차를 배에 싣는 일 시간
(simple_model.job_time, 출구까지 거리)이 가장 짧은 칸.

배정(assignments)은 간이 모형이 앞으로 나올 차를 세우는 방식(출고 시각 + 이동 시간 차례, 기본 채움 차례)을 그대로 따라 하며,
기본 칸이 그 차를 가둘 칸일 때만 다른 칸을 준다. 생산계획서는 main.py 와 같이 yard.plan_ref 로 PLAN_DIR(없으면 data/demo)에서 찾는다.
"""
from __future__ import annotations

import copy
import os
import sys
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "model"))
import simple_model  # noqa: E402  (RANK, NOT_TARGET, relocations_in 를 간이 모형과 같이 쓴다)

RANK = simple_model.RANK
NOT_TARGET = simple_model.NOT_TARGET
P = simple_model.PARAMS
ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=8)
def _read_plan(plan_ref: str):
    if not plan_ref:
        return None
    path = Path(os.environ.get("PLAN_DIR", ROOT / "data" / "demo")) / Path(plan_ref).name
    return simple_model.read_csv(path) if path.exists() else None


def get_plan(req: dict) -> list[dict] | None:
    """yard.plan_ref 로 생산계획서를 읽는다 (main.get_plan 과 같은 곳). 없으면 None"""
    return _read_plan(req["yard"].get("plan_ref") or "")


@lru_cache(maxsize=1)
def _sailing() -> dict:
    return {r["ship"]: r for r in simple_model.read_csv(simple_model.SAILING)} if simple_model.SAILING.exists() else {}


def ship_windows(req: dict) -> dict[str, tuple[float, float]]:
    """배마다 (선적 시작, 선적 마감). 간이 모형과 같이 yard.ships 에 load_start_s 가 없으면 운항 계획에서 채운다."""
    base = req.get("base_s", 0)
    ships = {s["ship"]: dict(s) for s in req["yard"].get("ships") or []}
    for k, r in _sailing().items():
        s = ships.setdefault(k, dict(ship=k, departure_s=int(float(r["departure_s"]))))
        s.setdefault("load_start_s", int(float(r["load_start_s"])))
    return {k: (max(base, s.get("load_start_s", base)), s["departure_s"] - P["load_cutoff_h"] * 3600)
            for k, s in ships.items()}


def _closures(req: dict, yard):
    return simple_model.closures(yard, req.get("events", []), req["yard"].get("closed_slots"))


def closed_slots(req: dict, yard) -> set[str]:
    """언제든 막히는 칸 모두: yard.closed_slots(범위 모양 또는 칸 이름)와 ZONE_CLOSED. 간이 모형의 closures 를 그대로 쓴다.
    받는 칸으로 쓰지 않는다 (곧 막힐 칸에 넣지 않게)."""
    out: set[str] = set()
    for slots, _, _ in _closures(req, yard):
        out |= slots
    return out


def closed_now(req: dict, yard) -> set[str]:
    """기준 시각에 이미 막힌 칸. 그 칸의 차는 꺼낼 수 없다(closed_retrievable 거짓, 재원과 정함)."""
    if simple_model.PARAMS["closed_retrievable"]:
        return set()
    return simple_model.closed_at(_closures(req, yard), req.get("base_s", 0))


def traps(req: dict, yard) -> list[tuple[set[str], float, float]]:
    """막히는 칸 묶음 [(칸, 시작, 끝)]. 기준 시각 뒤에도 막혀 있는 것만."""
    base = req.get("base_s", 0)
    return [(sl, a, b) for sl, a, b in _closures(req, yard) if b > base]

TRAP_MARGIN_S = 1800                            # 실을 차례 어림의 앞뒤 여유
FOREVER_LIKE = 10 ** 11                         # 간이 모형이 '못 실음'을 이 위로 낸다


def ship_of(vehicle: dict, default: str | None) -> str | None:
    """차의 배. 아직 정해지지 않았으면(빈 글자) default(다음에 떠날 배)."""
    return vehicle.get("ship") or default


def first_ship(req: dict) -> str | None:
    """다음에 떠날 배: 선적 마감이 기준 시각 뒤인 배 가운데 마감이 가장 이른 배. yard.ships 가 없으면 운항 계획으로."""
    base = req.get("base_s", 0)
    left = [(hi, k) for k, (_, hi) in ship_windows(req).items() if hi > base]
    return min(left)[1] if left else None


_REACH: dict = {}


def _by_reach(yard, lot: str, ship: str | None) -> list[str]:
    """주차장의 칸을 배에 싣는 일 시간 차례로. 요청마다 같으므로 한 번만 만든다."""
    if (lot, ship) not in P["road"]:
        ship = next(k for (l, k) in P["road"] if l == lot)
    key = (id(yard), lot, ship)
    if key not in _REACH:
        slots = [sl for sl in yard.order if yard.slot[sl]["lot"] == lot]
        _REACH[key] = sorted(slots, key=lambda sl: simple_model.job_time(yard, sl, ship, 0, P))
    return _REACH[key]


def baseline(req: dict, yard, plan_rows):
    """무대응을 간이 모형으로 돌린 (summary, detail)."""
    return simple_model.evaluate(copy.deepcopy(req), plan_rows, [], [], yard=yard)


def load_estimates(req: dict, plan_rows, detail: dict, nxt: str | None) -> dict[str, float]:
    """차마다 실을 차례의 어림 시각. 배마다 (지역 차례, seq) 차례로 선적 시작과 다 실린 시각 사이에 고르게 놓는다."""
    y = req["yard"]
    windows = ship_windows(req)
    dep = {s["ship"]: s["departure_s"] for s in y.get("ships") or []}
    cars: dict[str, list] = {}
    for v in y.get("vehicles", []):
        r = RANK.get(v.get("region"), NOT_TARGET)
        k = ship_of(v, nxt)
        if r != NOT_TARGET and k in windows:
            cars.setdefault(k, []).append((r, v.get("seq") or 0, v["vin"]))
    for row in plan_rows or []:
        if int(row["seq"]) < y.get("next_seq", 0):
            continue
        r = RANK.get(row.get("region"), NOT_TARGET)
        k = ship_of(row, nxt)
        if r != NOT_TARGET and k in windows:
            cars.setdefault(k, []).append((r, int(row["seq"]), row["vin"]))
    out = {}
    for k, lst in cars.items():
        start = max(windows[k][0], req.get("base_s", 0))
        end = detail.get("done_s", {}).get(k, windows[k][1])
        if end > FOREVER_LIKE:
            end = dep.get(k, windows[k][1])
        lst.sort()
        n = len(lst)
        for i, (_, _, vin) in enumerate(lst):
            out[vin] = start + (i + 0.5) / n * max(0.0, end - start)
    return out


def trapped(slot: str, when: float | None, tr) -> bool:
    """slot 에 선 차를 when 무렵에 실으려는데 그 칸이 막혀 있는가."""
    if when is None:
        return False
    return any(slot in sl and a - TRAP_MARGIN_S <= when < b + TRAP_MARGIN_S for sl, a, b in tr)


class _Plan:
    """기준 시각의 칸 상태를 복사해 두고, 옮길 때마다 고친다. req 와 yard 는 고치지 않는다."""

    def __init__(self, req: dict, yard, closed: set[str]):
        self.yard = yard
        self.closed = closed
        y = req["yard"]
        self.vehicle = {v["vin"]: v for v in y.get("vehicles", [])}
        # 간이 모형처럼 오는 중(reserved)인 칸도 찬 것으로 본다
        self.occ = {s["slot"]: s.get("vin") for s in y.get("slots", [])
                    if s.get("state") != "empty" and s["slot"] in yard.slot}
        self.reserved = {s["slot"] for s in y.get("slots", []) if s.get("state") == "reserved"}
        self.pending: set[str] = set()          # 아직 비울 차가 선 칸
        self.moves: list[dict] = []
        self.by_lot: dict[str, list[str]] = {}
        for sl in yard.order:
            self.by_lot.setdefault(yard.slot[sl]["lot"], []).append(sl)

    def parked(self, slot: str) -> bool:
        vin = self.occ.get(slot)
        return (vin is not None and slot not in self.reserved
                and self.vehicle.get(vin, {}).get("state") == "PARKED")

    def fillable(self, slot: str) -> bool:
        y = self.yard
        if slot in self.occ or slot in self.closed:
            return False
        if any(p in self.pending for p in y.stacks[y.slot[slot]["stack"]]):
            return False                        # 비울 차가 남은 줄에 넣으면 다시 막는다
        return all(d in self.occ for d in y.deeper(slot))

    def region_rank(self, vin: str | None) -> int:
        return RANK.get(self.vehicle.get(vin, {}).get("region"), NOT_TARGET)

    def blocks(self, slot: str, rank: int) -> int:
        """slot 에 rank 인 차를 세우면 새로 앞을 막게 되는 차 수: 같은 줄 안쪽에서 더 먼저 실릴 차."""
        return sum(1 for d in self.yard.deeper(slot) if self.region_rank(self.occ.get(d)) < rank)

    def destination(self, lot: str | None, avoid: str, rank: int = NOT_TARGET, ship: str | None = None) -> str | None:
        """받을 칸. 새로 막는 차가 가장 적은 칸을, 같으면 배에 싣는 일 시간이 짧은(출구에 가까운) 칸을 고른다.
        칸을 일 시간 차례로 미리 줄 세워 두므로, 새로 막는 차가 없는 첫 칸이 답이다."""
        best, best_cost = None, None
        for name in ([lot] if lot else sorted(self.by_lot)):
            for sl in _by_reach(self.yard, name, ship):
                if sl == avoid or not self.fillable(sl):
                    continue
                cost = self.blocks(sl, rank)
                if cost == 0:
                    if best_cost is None or best_cost > 0 or lot:
                        return sl
                    break
                if best_cost is None or cost < best_cost:
                    best, best_cost = sl, cost
        return best

    def move(self, slot: str, ship_default: str | None = None) -> bool:
        """slot 의 차를 같은 주차장의 다른 칸으로. 통로 쪽 차를 먼저 옮긴다. 못 옮기면 False."""
        if slot not in self.occ:
            return True                         # 이미 옮겼다
        ahead = sorted((n for n in self.yard.nearer(slot) if n in self.occ), key=lambda n: self.yard.slot[n]["rows"])
        if any(not self.parked(n) for n in ahead) or not self.parked(slot):
            return False                        # 오는 중인 차는 moves 로 옮길 수 없다
        for n in ahead + [slot]:
            v = self.vehicle.get(self.occ[n], {})
            to = self.destination(self.yard.slot[n]["lot"], n, self.region_rank(self.occ[n]), ship_of(v, ship_default))
            if to is None:
                return False
            vin = self.occ.pop(n)
            self.pending.discard(n)
            self.occ[to] = vin
            self.moves.append(dict(vin=vin, from_slot=n, to_slot=to, order=len(self.moves) + 1))
        return True


def load_rank(vehicle: dict) -> tuple:
    return RANK.get(vehicle.get("region"), NOT_TARGET), vehicle.get("seq") or 0


def arrivals(req: dict, plan) -> list[tuple[float, int, dict]]:
    """앞으로 나올 차 [(칸에 서는 시각, seq, 계획서 줄)]. 간이 모형의 4단계와 같은 계산 (출고 지연 포함)."""
    y = req["yard"]
    delays = [e for e in req.get("events", []) if e.get("type") == "DELIVERY_DELAY"]
    left = [e["count"] for e in delays]
    push: dict[str, float] = {}
    out = []
    for r in plan or []:
        seq = int(r["seq"])
        if seq < y.get("next_seq", 0):
            continue
        off = int(r["plan_off_s"]) + push.get(r["factory"], 0)
        for i, e in enumerate(delays):
            if r["factory"] == e["target"] and off >= e["start_s"] and left[i] > 0:
                off += e["delay_s"]
                left[i] -= 1
                if left[i] == 0 and P["delay_pushes_followers"]:
                    push[r["factory"]] = push.get(r["factory"], 0) + e["delay_s"]
        out.append((off + P["t_transit"].get(r["factory"], 400), seq, r))
    out.sort(key=lambda a: a[0])
    return out


def assign_arrivals(req: dict, yard, plan_rows, state: _Plan, tr, est, ships: set | None, nxt) -> list[dict]:
    """폐쇄가 끝나기 전에 들어오는 차를 간이 모형의 기본 채움 차례대로 세워 보고,
    그 칸이 그 차를 가둘 칸이면 언제든 막히지 않는 칸을 배정한다. ships 가 있으면 그 배의 차만."""
    last = max((b for _, _, b in tr), default=-1)
    occ = dict(state.occ)
    closes = _closures(req, yard)
    order = yard.order
    trap_slots = set().union(*(sl for sl, _, _ in tr)) if tr else set()
    safe = [sl for sl in order if sl not in trap_slots and sl not in state.closed]
    out = []
    pointer = safe_ptr = 0

    def fillable(sl, shut):
        return sl not in occ and sl not in shut and all(d in occ for d in yard.deeper(sl))

    for t, _, r in arrivals(req, plan_rows):
        if t >= last:
            break
        while pointer < len(order) and order[pointer] in occ:
            pointer += 1
        shut = simple_model.closed_at(closes, t)
        slot = next((order[k] for k in range(pointer, len(order)) if fillable(order[k], shut)), None)
        if slot is None:
            break
        if slot in trap_slots and trapped(slot, est.get(r["vin"]), tr) and (ships is None or ship_of(r, nxt) in ships):
            while safe_ptr < len(safe) and safe[safe_ptr] in occ:
                safe_ptr += 1
            alt = next((safe[k] for k in range(safe_ptr, len(safe)) if fillable(safe[k], shut)), None)
            if alt is not None:
                slot = alt
                out.append(dict(vin=r["vin"], slot=alt))
        occ[slot] = r["vin"]
    return out


def _score(req: dict, plan_rows, yard, moves, assignments) -> tuple:
    s, _ = simple_model.evaluate(copy.deepcopy(req), plan_rows, moves, assignments, yard=yard)
    late = sum(1 for x in s.get("ships", []) if not x.get("on_time"))
    return late, s["load_time_s"], s["blocked"]


def propose(req: dict, yard) -> tuple[list[dict], list[dict]]:
    level = req.get("level")
    if level == "NONE":
        return [], []
    closed = closed_slots(req, yard)
    if not closed:
        return [], []                           # AMR_FAULT, DELIVERY_DELAY 는 아직 옮기지 않는다
    locked = closed_now(req, yard)              # 이미 막혀 꺼낼 수 없는 칸
    tr = traps(req, yard)
    plan_rows = get_plan(req)
    nxt = first_ship(req)
    none_summary, none_detail = baseline(req, yard, plan_rows)
    est = load_estimates(req, plan_rows, none_detail, nxt)
    ships = {nxt} if level == "SMALL" else None

    probe = _Plan(req, yard, closed)

    def is_target(sl):
        v = probe.vehicle.get(probe.occ[sl], {})
        return (sl not in locked and probe.parked(sl) and probe.region_rank(probe.occ[sl]) != NOT_TARGET
                and (ships is None or ship_of(v, nxt) in ships) and trapped(sl, est.get(v.get("vin")), tr))

    targets = sorted((sl for sl in probe.occ if sl in closed and is_target(sl)),
                     key=lambda sl: est.get(probe.occ[sl], 0.0))

    def build(slots):
        state = _Plan(req, yard, closed)
        state.pending = set(slots)
        for sl in slots:
            state.move(sl, nxt)
        assignments = []
        if level in ("MEDIUM", "LARGE"):
            for sl in sorted(state.reserved & closed):
                vin = state.occ.get(sl)
                v = state.vehicle.get(vin, {})
                if vin and trapped(sl, est.get(vin), tr):
                    to = state.destination(None, sl, state.region_rank(vin), ship_of(v, nxt))
                    if to:
                        state.occ[to] = state.occ.pop(sl)
                        assignments.append(dict(vin=vin, slot=to))
        assignments += assign_arrivals(req, yard, plan_rows, state, tr, est, ships, nxt)
        return state, state.moves, assignments

    tries = [targets[:n] for n in sorted({len(targets), len(targets) // 2, 0}, reverse=True)]
    if level == "LARGE":                        # 앞을 막을 차를 더 옮겨 본다
        state, _, _ = build(targets)
        lots = {yard.slot[sl]["lot"] for sl in closed}
        blockers = [sl for sl, _ in simple_model.relocations_in(yard, state.occ, state.region_rank)
                    if yard.slot[sl]["lot"] in lots and sl not in closed and sl in probe.occ and probe.parked(sl)]
        blockers.sort(key=lambda sl: est.get(probe.occ[sl], 0.0))
        tries = [targets + blockers] + tries if blockers else tries

    late0 = sum(1 for x in none_summary.get("ships", []) if not x.get("on_time"))
    best = ((late0, none_summary["load_time_s"], 0), [], [])          # 무대응
    seen = set()
    for slots in tries:
        if tuple(slots) in seen:
            continue
        seen.add(tuple(slots))
        _, mv, asg = build(slots)
        if not mv and not asg:
            continue
        late, load, blocked = _score(req, plan_rows, yard, mv, asg)
        if blocked == 0 and (late, load, len(mv)) < best[0]:
            best = ((late, load, len(mv)), mv, asg)
    return best[1], best[2]
