"""대응안 생성 (C-01, 연창). v0: Unreal 가짜 응답 규칙(docs/dashboard/backend.md)을 그대로 옮긴 것.

계산 서버는 단계마다 이 함수로 재배치 목록을 받고, 간이 모형(model/simple_model.py, C-02)으로 그 결과를 어림한다.

    propose(req, yard) -> (moves, assignments)

- req: M3 를 dict 로 푼 것 (base_s, level, yard, events). 값이 없는 칸은 빠져 있다
- yard: simple_model.Yard. 여러 요청이 같이 쓰므로 고치지 않는다
- moves: [{"vin", "from_slot", "to_slot", "order"}]  이미 서 있는 차를 옮긴다 (명세 6.3)
- assignments: [{"vin" 또는 "seq", "slot"}]          아직 주차하지 않은 차가 설 칸 (명세 6.3)

단계 (ZONE_CLOSED 일 때. 막히는 칸은 간이 모형의 closures 와 같다):
- SMALL : 막히는 칸에 선 차 가운데 가장 먼저 떠나는 배에 실을 차
- MEDIUM: 막히는 칸에 선 차 모두. 막히는 칸에 오는 중(reserved)인 차는 assignments 로 다른 칸을 준다
- LARGE : MEDIUM 에 더해, 같은 주차장 다른 구역에서 선적 때 앞을 막을 차(간이 모형이 옮겨 세움으로 셀 차)
- AMR_FAULT, DELIVERY_DELAY 는 v0 에서 옮기는 차가 없다 (가짜 응답과 같음)
- 막히는 칸은 간이 모형의 closures 로 구한다(yard.closed_slots 범위 모양과 ZONE_CLOSED).
  기준 시각에 이미 막힌 칸의 차는 꺼낼 수 없으므로 옮기지 않는다. 폐쇄가 지금 시작되면 SMALL, MEDIUM 은 옮길 차가 없다

재배치가 지키는 조건 (api.md "재배치가 지켜야 할 조건", 간이 모형의 검사와 같음):
- 같은 주차장 안에서만 옮긴다
- 통로 쪽에 차가 있으면 그 차를 먼저 옮긴다 (작은 order). 오는 중인 차가 막고 있으면 그 차는 옮기지 않는다
- 받는 칸은 비어 있고, 막히지 않았고, 안쪽 칸이 모두 찼다
- 받는 칸은 아직 비울 차가 남은 줄에는 두지 않는다 (다시 막지 않게)

받는 칸 고르기 (v1): 같은 줄 안쪽에 더 먼저 실릴 지역의 차가 있으면 옮긴 차가 그 앞을 막아 선적 때 옮겨 세움이 는다.
그래서 새로 막는 차 수가 가장 적은 칸을, 같으면 기본 채움 차례가 빠른 칸을 고른다.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "model"))
import simple_model  # noqa: E402  (RANK, NOT_TARGET, relocations_in 를 간이 모형과 같이 쓴다)

RANK = simple_model.RANK
NOT_TARGET = simple_model.NOT_TARGET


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

    def destination(self, lot: str | None, avoid: str, rank: int = NOT_TARGET) -> str | None:
        """받을 칸. 새로 막는 차가 가장 적은 칸을, 같으면 기본 채움 차례가 빠른 칸을 고른다."""
        best, best_cost = None, None
        for name in ([lot] if lot else list(self.by_lot)):
            for sl in self.by_lot.get(name, []):
                if sl == avoid or not self.fillable(sl):
                    continue
                cost = self.blocks(sl, rank)
                if cost == 0:
                    return sl
                if best_cost is None or cost < best_cost:
                    best, best_cost = sl, cost
        return best

    def move(self, slot: str) -> bool:
        """slot 의 차를 같은 주차장의 다른 칸으로. 통로 쪽 차를 먼저 옮긴다. 못 옮기면 False."""
        if slot not in self.occ:
            return True                         # 이미 옮겼다
        ahead = sorted((n for n in self.yard.nearer(slot) if n in self.occ), key=lambda n: self.yard.slot[n]["rows"])
        if any(not self.parked(n) for n in ahead) or not self.parked(slot):
            return False                        # 오는 중인 차는 moves 로 옮길 수 없다
        for n in ahead + [slot]:
            to = self.destination(self.yard.slot[n]["lot"], n, self.region_rank(self.occ[n]))
            if to is None:
                return False
            vin = self.occ.pop(n)
            self.pending.discard(n)
            self.occ[to] = vin
            self.moves.append(dict(vin=vin, from_slot=n, to_slot=to, order=len(self.moves) + 1))
        return True


def load_rank(vehicle: dict) -> tuple:
    return RANK.get(vehicle.get("region"), NOT_TARGET), vehicle.get("seq") or 0


def propose(req: dict, yard) -> tuple[list[dict], list[dict]]:
    level = req.get("level")
    if level == "NONE":
        return [], []
    closed = closed_slots(req, yard)
    locked = closed_now(req, yard)                  # 이미 막혀 꺼낼 수 없는 칸
    if not closed:
        return [], []                           # v0: AMR_FAULT, DELIVERY_DELAY 는 옮기지 않는다

    plan = _Plan(req, yard, closed)
    inside = [sl for sl in plan.occ if sl in closed and sl not in locked and plan.parked(sl)]
    if level == "SMALL":
        ship = first_ship(req)
        inside = [sl for sl in inside if plan.vehicle[plan.occ[sl]].get("ship") == ship]
    targets = sorted(inside, key=lambda sl: load_rank(plan.vehicle[plan.occ[sl]]))

    if level == "LARGE":
        lots = {yard.slot[sl]["lot"] for sl in closed}
        rank = lambda vin: RANK.get(plan.vehicle.get(vin, {}).get("region"), NOT_TARGET)   # noqa: E731
        blockers = [sl for sl, _ in simple_model.relocations_in(yard, plan.occ, rank)
                    if yard.slot[sl]["lot"] in lots and sl not in closed and plan.parked(sl)]
        targets += sorted(blockers, key=lambda sl: load_rank(plan.vehicle[plan.occ[sl]]))

    plan.pending = set(targets)
    for sl in targets:
        plan.move(sl)

    assignments = []
    if level in ("MEDIUM", "LARGE"):
        for sl in sorted(plan.reserved & closed):
            vin = plan.occ.get(sl)
            to = plan.destination(None, sl, plan.region_rank(vin))
            if vin and to:
                plan.occ[to] = plan.occ.pop(sl)
                assignments.append(dict(vin=vin, slot=to))
    return plan.moves, assignments
