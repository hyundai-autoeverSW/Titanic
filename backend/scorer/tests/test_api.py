"""계산 서버 API 가 명세 4절(M3 → M4, M7 → M8)대로 답하는지 본다.

요청은 시연용 데이터(data/demo/initial_yard.json, events.json)로 만든다. 명세 예시 M3 는 아직 develop 에 없어서 쓰지 않는다.
"""
import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

DEMO = Path(__file__).resolve().parents[1] / "data" / "demo"
LEVELS = ["NONE", "SMALL", "MEDIUM", "LARGE"]
SUMMARY_KEYS = {"relocations", "out_of_order", "blocked", "load_time_s", "exit_wait_avg_s", "exit_wait_max_s", "departures", "moved"}


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


@pytest.fixture(scope="module")
def m3():
    state = json.loads((DEMO / "initial_yard.json").read_text(encoding="utf-8"))
    events = json.loads((DEMO / "events.json").read_text(encoding="utf-8"))
    return dict(level="NONE", base_s=state["base_s"], yard=state["yard"], events=[events["events"][0]])


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["layout_slots"] == 12150


@pytest.mark.parametrize("level", LEVELS)
def test_evaluate_shape(client, m3, level):
    r = client.post("/evaluate", json=dict(m3, level=level))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["level"] == level
    assert SUMMARY_KEYS <= set(body["summary"])
    assert all(isinstance(body["summary"][k], int) for k in SUMMARY_KEYS)
    assert isinstance(body["moves"], list) and isinstance(body["assignments"], list)
    assert body["scorer_version"].startswith("scorer@")
    assert body["elapsed_ms"] < 2000                    # 단계 하나 2초 이하 (MODEL.md 목표)


def test_none_has_no_moves(client, m3):
    body = client.post("/evaluate", json=m3).json()
    assert body["moves"] == [] and body["summary"]["moved"] == 0


def test_missing_level(client, m3):
    bad = copy.deepcopy(m3)
    del bad["level"]
    r = client.post("/evaluate", json=bad)
    assert r.status_code == 400
    assert r.json()["code"] == "MISSING_FIELD" and r.json()["field"] == "level"


def test_no_events(client, m3):
    r = client.post("/evaluate", json=dict(m3, events=[]))
    assert r.status_code == 400 and r.json()["code"] == "INVALID_FIELD"


def test_token(client, m3, monkeypatch):
    monkeypatch.setenv("SCORER_TOKEN", "secret")
    assert client.post("/evaluate", json=m3).status_code == 401
    assert client.post("/evaluate", json=m3, headers={"X-Scorer-Token": "secret"}).status_code == 200
    assert client.get("/health").status_code == 200        # /health 는 검사하지 않는다


def test_recommend(client, m3):
    results = []
    for level in LEVELS:
        body = client.post("/evaluate", json=dict(m3, level=level)).json()
        results.append(dict(level=level, summary=body["summary"]))
    r = client.post("/recommend", json=dict(events=m3["events"], results=results))
    assert r.status_code == 200
    assert r.json()["level"] in LEVELS and r.json()["reason"]
