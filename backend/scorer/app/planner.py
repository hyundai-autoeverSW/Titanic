"""대응안 생성 (C-01, 연창). v2: 갇힐 차만 미리 빼고, 빼낸 자리에 새 차가 서지 않게 칸을 배정한다.

계산 서버는 단계마다 이 함수로 재배치 목록을 받고, 간이 모형(model/simple_model.py, C-02)으로 그 결과를 어림한다.

    propose(req, yard) -> (moves, assignments)

- req: M3 를 dict 로 푼 것 (base_s, level, yard, events). 값이 없는 칸은 빠져 있다
- yard: simple_model.Yard. 여러 요청이 같이 쓰므로 고치지 않는다
- moves: [{"vin", "from_slot", "to_slot", "order"}]  이미 서 있는 차를 옮긴다 (명세 6.3)
- assignments: [{"vin" 또는 "seq", "slot"}]          아직 주차하지 않은 차가 설 칸 (명세 6.3)

갇힘: 차가 선 칸이 막히는 기간이 그 차의 배 선적 기간(선적 시작 ~ 출항 load_cutoff_h 시간 전)과 겹치면 갇힌다.
막히는 칸은 간이 모형의 closures(yard.closed_slots 범위 모양과 ZONE_CLOSED)로 구한다.
막힘이 선적 전에 끝나면 차는 선적 때 그대로 꺼낼 수 있으므로 옮기지 않는다 (옮기면 로봇 시간만 든다).

단계 (v2):
- SMALL : 갇힐 차 가운데 가장 먼저 떠나는 배의 차를 미리 뺀다. 그 배의 차가 폐쇄 전에 갇힐 칸에 서지 않게 칸을 배정한다
- MEDIUM: 갇힐 차 모두를 미리 빼고, 폐쇄 전에 들어오는 차 모두가 갇힐 칸에 서지 않게 배정한다.
          막힐 칸에 오는 중(reserved)인 차도 다른 칸을 준다
- LARGE : MEDIUM 에 더해, 같은 주차장에서 선적 때 앞을 막을 차를 미리 옮긴다.
          단 간이 모형으로 돌려 늦는 배 수와 선적 시간이 MEDIUM 보다 나아지는 묶음만 남긴다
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


def trapped(slot: str, ship: str | None, tr, windows) -> bool:
    """slot 에 선 ship 의 차가 선적 기간에 막혀 꺼내지 못하는가."""
    if ship not in windows:
        return False
    lo, hi = windows[ship]
    return any(slot in sl and a < hi and b > lo for sl, a, b in tr)


def first_ship(req: dict) -> str | None:
    ships = req["yard"].get("ships") or []
    return min(ships, key=lambda s: s.get("departure_s", 0))["ship"] if ships else None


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
        """받을 칸. 새로 막는 차가 가장 적은 칸을, 같으면 배에 싣는 일 시간이 짧은(출구에 가까운) 칸을 고른다."""
        best, best_cost = None, None
        for name in ([lot] if lot else list(self.by_lot)):
            for sl in self.by_lot.get(name, []):
                if sl == avoid or not self.fillable(sl):
                    continue
                cost = (self.blocks(sl, rank), self.reach(sl, ship))
                if best_cost is None or cost < best_cost:
                    best, best_cost = sl, cost
        return best

    def reach(self, slot: str, ship: str | None) -> float:
        lot = self.yard.slot[slot]["lot"]
        if (lot, ship) not in P["road"]:
            ship = next(k for (l, k) in P["road"] if l == lot)
        return simple_model.job_time(self.yard, slot, ship, 0, P)

    def move(self, slot: str) -> bool:
        """slot 의 차를 같은 주차장의 다른 칸으로. 통로 쪽 차를 먼저 옮긴다. 못 옮기면 False."""
        if slot not in self.occ:
            return True                         # 이미 옮겼다
        ahead = sorted((n for n in self.yard.nearer(slot) if n in self.occ), key=lambda n: self.yard.slot[n]["rows"])
        if any(not self.parked(n) for n in ahead) or not self.parked(slot):
            return False                        # 오는 중인 차는 moves 로 옮길 수 없다
        for n in ahead + [slot]:
            v = self.vehicle.get(self.occ[n], {})
            to = self.destination(self.yard.slot[n]["lot"], n, self.region_rank(self.occ[n]), v.get("ship"))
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


def assign_arrivals(req: dict, yard, plan_rows, state: _Plan, tr, windows, ships: set[str] | None) -> list[dict]:
    """폐쇄가 시작되기 전에 들어오는 차를 간이 모형의 기본 채움 차례대로 세워 보고,
    그 칸이 그 차를 가둘 칸이면 가두지 않을 칸을 배정한다. ships 가 있으면 그 배의 차만."""
    last = max((a for _, a, _ in tr), default=-1)
    occ = dict(state.occ)
    closes = _closures(req, yard)
    order = yard.order
    out = []
    pointer = 0

    def first_free(start, shut, ship=None):
        for k in range(start, len(order)):
            sl = order[k]
            if (sl not in occ and sl not in shut and all(d in occ for d in yard.deeper(sl))
                    and not (ship and trapped(sl, ship, tr, windows))):
                return sl
        return None

    for t, _, r in arrivals(req, plan_rows):
        if t >= last:
            break
        while pointer < len(order) and order[pointer] in occ:
            pointer += 1
        shut = simple_model.closed_at(closes, t)
        slot = first_free(pointer, shut)
        if slot is None:
            break
        ship = r.get("ship")
        if trapped(slot, ship, tr, windows) and (ships is None or ship in ships):
            alt = first_free(pointer, shut, ship)
            if alt is not None:
                slot = alt
                out.append(dict(vin=r["vin"], slot=alt))
        occ[slot] = r["vin"]
    return out


def _score(req: dict, plan_rows, yard, moves, assignments) -> tuple:
    s, _ = simple_model.evaluate(copy.deepcopy(req), plan_rows, moves, assignments, yard=yard)
    late = sum(1 for x in s.get("ships", []) if not x.get("on_time"))
    return late, s["load_time_s"], s["blocked"]


def _plan_moves(req, yard, closed, targets) -> _Plan:
    state = _Plan(req, yard, closed)
    state.pending = set(targets)
    for sl in targets:
        state.move(sl)
    return state


def propose(req: dict, yard) -> tuple[list[dict], list[dict]]:
    level = req.get("level")
    if level == "NONE":
        return [], []
    closed = closed_slots(req, yard)
    if not closed:
        return [], []                           # AMR_FAULT, DELIVERY_DELAY 는 아직 옮기지 않는다
    locked = closed_now(req, yard)              # 이미 막혀 꺼낼 수 없는 칸
    tr = traps(req, yard)
    windows = ship_windows(req)
    plan_rows = get_plan(req)

    ships = {first_ship(req)} if level == "SMALL" else None
    probe = _Plan(req, yard, closed)

    def is_target(sl):
        v = probe.vehicle.get(probe.occ[sl], {})
        return (sl not in locked and probe.parked(sl) and probe.region_rank(probe.occ[sl]) != NOT_TARGET
                and (ships is None or v.get("ship") in ships) and trapped(sl, v.get("ship"), tr, windows))

    targets = sorted((sl for sl in probe.occ if sl in closed and is_target(sl)),
                     key=lambda sl: load_rank(probe.vehicle[probe.occ[sl]]))

    def build(slots):
        state = _plan_moves(req, yard, closed, slots)
        assignments = []
        if level in ("MEDIUM", "LARGE"):
            for sl in sorted(state.reserved & closed):
                vin = state.occ.get(sl)
                to = state.destination(None, sl, state.region_rank(vin), state.vehicle.get(vin, {}).get("ship"))
                if vin and to:
                    state.occ[to] = state.occ.pop(sl)
                    assignments.append(dict(vin=vin, slot=to))
        assignments += assign_arrivals(req, yard, plan_rows, state, tr, windows, ships)
        return state, state.moves, assignments

    state, moves, assignments = build(targets)

    if level == "LARGE":                        # 앞을 막을 차를 더 옮겨 보고, 간이 모형으로 나아질 때만 남긴다
        lots = {yard.slot[sl]["lot"] for sl in closed}
        blockers = [sl for sl, _ in simple_model.relocations_in(yard, state.occ, state.region_rank)
                    if yard.slot[sl]["lot"] in lots and sl not in closed and sl in probe.occ and probe.parked(sl)]
        blockers.sort(key=lambda sl: load_rank(probe.vehicle[probe.occ[sl]]))
        best = (_score(req, plan_rows, yard, moves, assignments), moves, assignments)
        for n in sorted({len(blockers), len(blockers) // 2, len(blockers) // 4} - {0}, reverse=True):
            _, mv, asg = build(targets + blockers[:n])
            score = _score(req, plan_rows, yard, mv, asg)
            if score[2] == 0 and score[:2] < best[0][:2]:
                best = (score, mv, asg)
        moves, assignments = best[1], best[2]
    return moves, assignments
