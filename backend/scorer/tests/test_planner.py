"""대응안 생성(app/planner.py, C-01)이 단계마다 조건을 지키는 재배치를 내는지 본다."""
import copy
import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "model"))
import simple_model as M  # noqa: E402
from app import planner  # noqa: E402

DEMO = ROOT / "data" / "demo"
LEVELS = ["SMALL", "MEDIUM", "LARGE"]


@pytest.fixture(scope="module")
def yard():
    return M.Yard()


@pytest.fixture(scope="module")
def demo():
    state = json.loads((DEMO / "initial_yard.json").read_text(encoding="utf-8"))
    events = json.loads((DEMO / "events.json").read_text(encoding="utf-8"))["events"]
    return state, {e["type"]: e for e in events}


def request(demo, level, kind="ZONE_CLOSED"):
    state, events = demo
    return dict(level=level, base_s=state["base_s"], yard=state["yard"], events=[events[kind]])


def test_none_is_empty(yard, demo):
    assert planner.propose(request(demo, "NONE"), yard) == ([], [])


@pytest.mark.parametrize("kind", ["AMR_FAULT", "DELIVERY_DELAY"])
def test_v0_moves_nothing_without_closure(yard, demo, kind):
    for level in LEVELS:
        assert planner.propose(request(demo, level, kind), yard) == ([], [])


@pytest.mark.parametrize("level", LEVELS)
def test_moves_pass_model_checks(yard, demo, level):
    """간이 모형이 하나도 건너뛰지 않는다(blocked 0). Unreal 이 건너뛰는 조건과 같다."""
    req = request(demo, level)
    moves, assignments = planner.propose(req, yard)
    assert moves, "A4 에 차가 있으므로 옮길 차가 있어야 한다"
    summary, _ = M.evaluate(copy.deepcopy(req), None, moves, assignments, yard=yard)
    assert summary["blocked"] == 0
    assert summary["moved"] == len(moves)


@pytest.mark.parametrize("level", LEVELS)
def test_rules(yard, demo, level):
    req = request(demo, level)
    moves, _ = planner.propose(req, yard)
    closed = planner.closed_slots(req, yard)
    assert [m["order"] for m in moves] == list(range(1, len(moves) + 1))
    assert len({m["vin"] for m in moves}) == len(moves)            # 한 차를 두 번 옮기지 않는다
    for m in moves:
        assert yard.slot[m["from_slot"]]["lot"] == yard.slot[m["to_slot"]]["lot"]
        assert m["to_slot"] not in closed


def test_levels_grow(yard, demo):
    """SMALL ⊆ MEDIUM ⊆ LARGE. 막힌 구역의 차는 MEDIUM 부터 모두 나간다."""
    moved = {lv: {m["vin"] for m in planner.propose(request(demo, lv), yard)[0]} for lv in LEVELS}
    assert moved["SMALL"] <= moved["MEDIUM"] <= moved["LARGE"]
    req = request(demo, "MEDIUM")
    closed = planner.closed_slots(req, yard)
    inside = {s["vin"] for s in req["yard"]["slots"] if s["slot"] in closed}
    assert inside <= moved["MEDIUM"]


def test_no_worse_than_none(yard, demo):
    """옮긴 차가 다른 차 앞을 새로 막아 옮겨 세움이 무대응보다 늘면 안 된다 (v1 받는 칸 고르기)."""
    plan = M.read_csv(DEMO / "production_plan.csv")

    def relocations(level):
        req = request(demo, level)
        moves, assignments = planner.propose(req, yard)
        return M.evaluate(copy.deepcopy(req), plan, moves, assignments, yard=yard)[0]["relocations"]

    base = relocations("NONE")
    for level in LEVELS:
        assert relocations(level) <= base, level


def test_small_takes_first_ship_cars(yard, demo):
    req = request(demo, "SMALL")
    moves, _ = planner.propose(req, yard)
    ship = planner.first_ship(req)
    closed = planner.closed_slots(req, yard)
    vehicle = {v["vin"]: v for v in req["yard"]["vehicles"]}
    targets = {m["vin"] for m in moves if m["from_slot"] in closed and vehicle[m["vin"]]["ship"] == ship}
    others = [m for m in moves if m["vin"] not in targets]
    assert targets
    # 다른 배의 차는 앞을 막아서 같이 옮긴 차뿐이다
    assert all(vehicle[m["vin"]]["ship"] != ship or m["from_slot"] not in closed for m in others)


def test_request_and_yard_not_changed(yard, demo):
    req = request(demo, "LARGE")
    before = json.dumps(req, sort_keys=True)
    slots_before = len(yard.slot)
    planner.propose(req, yard)
    assert json.dumps(req, sort_keys=True) == before
    assert len(yard.slot) == slots_before


def test_fast_enough(yard, demo):
    started = time.perf_counter()
    for level in LEVELS:
        planner.propose(request(demo, level), yard)
    assert time.perf_counter() - started < 6.0                   # 단계 하나 2초 (MODEL.md 목표)


def test_closed_slots_range_shape(yard, demo):
    """api.md 확정 모양 yard.closed_slots {zone, columns: [처음, 끝], until_s} 를 받는다. 지금 막힌 칸의 차는 꺼내지 않는다."""
    state, _ = demo
    y = copy.deepcopy(state["yard"])
    y["closed_slots"] = [{"zone": "A4", "columns": [1, 3], "until_s": None}]
    req = dict(level="MEDIUM", base_s=state["base_s"], yard=y, events=[])
    locked = planner.closed_now(req, yard)
    assert locked and all(yard.slot[s]["zone"] == "A4" and yard.slot[s]["column"] <= 3 for s in locked)
    moves, assignments = planner.propose(req, yard)
    assert all(m["from_slot"] not in locked and m["to_slot"] not in locked for m in moves)
    summary, _ = M.evaluate(copy.deepcopy(req), None, moves, assignments, yard=yard)
    assert summary["blocked"] == 0


@pytest.mark.parametrize("level", LEVELS)
def test_closure_starting_now(yard, demo, level):
    """폐쇄가 기준 시각에 시작되면 막힌 구역의 차는 꺼낼 수 없다(재원과 정함). 간이 모형이 건너뛸 재배치를 내지 않는다."""
    req = request(demo, level)
    req["events"] = [dict(req["events"][0], start_s=req["base_s"])]
    moves, assignments = planner.propose(req, yard)
    closed = planner.closed_slots(req, yard)
    assert all(m["from_slot"] not in closed for m in moves)
    summary, _ = M.evaluate(copy.deepcopy(req), None, moves, assignments, yard=yard)
    assert summary["blocked"] == 0
