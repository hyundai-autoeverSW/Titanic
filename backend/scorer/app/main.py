"""계산 서버 (C-05). 명세 docs/specs/02-interface.md 4절의 계산 서버 API.

- POST /evaluate   M3 → M4   대응안(C-01, app/planner.py)을 받아 간이 모형(C-02, model/simple_model.py)으로 어림한다
- POST /recommend  M7 → M8   추천(C-09, app/recommend.py)
- GET  /health     200

주소, 메시지, 토큰, 오류 모양은 도현의 가짜 계산 서버(backend/fake-scorer)와 같다. 서버는 주소만 바꿔 끼우면 된다.
"""
from __future__ import annotations

import csv
import hmac
import logging
import os
import sys
import time
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import planner
from .models import EvaluateRequest, EvaluateResponse, RecommendRequest, RecommendResponse
from .recommend import recommend as pick_recommendation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "model"))
import simple_model  # noqa: E402

VERSION = "0.1.0"
log = logging.getLogger("scorer")
app = FastAPI(title="scorer", version=VERSION, description="계산 서버: 대응안을 만들고 간이 모형으로 예상치를 낸다")

# 간이 모형이 아직 추정하지 않는 칸. 명세 6.4 는 정수를 요구하고, null 허용은 PR #4 에 제안만 했다.
# 정해지기 전까지 코어로 잰 기본 실행의 값(공장 출구에서 기다린 시간 평균 2.5초, 최대 65초)을 그대로 넣는다. 임시 값이다
PLACEHOLDER = {"exit_wait_avg_s": 3, "exit_wait_max_s": 65}


@lru_cache(maxsize=1)
def get_yard() -> simple_model.Yard:
    yard = simple_model.Yard()
    log.info("칸 %d개", len(yard.slot))
    return yard


@lru_cache(maxsize=8)
def get_plan(plan_ref: str) -> list[dict] | None:
    """yard.plan_ref(파일 이름)로 생산계획서를 찾는다. PLAN_DIR 이 없으면 data/demo/ 에서 찾는다."""
    if not plan_ref:
        return None
    path = Path(os.environ.get("PLAN_DIR", ROOT / "data" / "demo")) / Path(plan_ref).name
    if not path.exists():
        log.warning("생산계획서 %s 가 없다. 앞으로 나올 차 없이 계산한다", path)
        return None
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def scorer_version() -> str:
    return os.environ.get("SCORER_VERSION", f"scorer@{VERSION}")


def error(status: int, code: str, message: str, field: str | None = None) -> JSONResponse:
    body = {"code": code, "message": message}
    if field:
        body["field"] = field
    return JSONResponse(status_code=status, content=body)


@app.middleware("http")
async def check_token(request: Request, call_next):
    token = os.environ.get("SCORER_TOKEN", "").strip()
    if token and request.url.path != "/health":
        given = request.headers.get("X-Scorer-Token", "")
        if not hmac.compare_digest(given.encode(), token.encode()):
            return error(401, "UNAUTHORIZED", "X-Scorer-Token 이 맞지 않습니다.")
    return await call_next(request)


def _field(loc: tuple) -> str:
    out = ""
    for part in loc[1:] if loc and loc[0] == "body" else loc:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out


@app.exception_handler(RequestValidationError)
async def invalid_body(_: Request, exc: RequestValidationError):
    first = (exc.errors() or [{}])[0]
    field = _field(tuple(first.get("loc", ())))
    if first.get("type") == "missing":
        return error(400, "MISSING_FIELD", f"{field} 이 없습니다.", field or None)
    return error(400, "INVALID_FIELD", f"{field or '본문'} 이 틀렸습니다: {first.get('msg', '')}", field or None)


@app.get("/health")
async def health():
    return {"status": "ok", "scorer_version": scorer_version(), "layout_slots": len(get_yard().slot)}


def run(req: EvaluateRequest) -> dict:
    body = req.model_dump(mode="json", exclude_none=True)
    yard = get_yard()
    moves, assignments = planner.propose(body, yard)
    summary, _ = simple_model.evaluate(body, get_plan(body["yard"].get("plan_ref", "")), moves, assignments, yard=yard)
    for k, v in PLACEHOLDER.items():
        if summary.get(k) is None:
            summary[k] = v
    return dict(summary=summary, moves=moves, assignments=assignments)


@app.post("/evaluate", response_model=EvaluateResponse, response_model_exclude_none=True)
async def evaluate(req: EvaluateRequest):
    started = time.perf_counter()
    try:
        out = await run_in_threadpool(run, req)
    except Exception:                                   # 계산 중 오류는 500. 서버는 SCORER_ERROR 로 기록한다 (명세 4절)
        log.exception("evaluate 실패")
        return error(500, "INTERNAL", "계산 중 오류가 났습니다.")
    return EvaluateResponse(level=req.level, scorer_version=scorer_version(),
                            elapsed_ms=round((time.perf_counter() - started) * 1000), **out)


@app.post("/recommend", response_model=RecommendResponse)
async def recommend(req: RecommendRequest):
    return pick_recommendation(req.results)
