"""추천 (C-09, 연창·우린). 기준은 정해지지 않았다(명세 정해지지 않은 것 "추천의 기준").

정하기 전까지는 Unreal 의 가짜 응답과 같은 규칙을 쓴다 (docs/dashboard/backend.md):
배가 모두 정시인 단계 가운데 moved 가 가장 적은 것. 정시인 단계가 없으면 선적 시간이 가장 짧은 것.
"""
from .models import LevelResult, RecommendResponse

NAME = {"NONE": "무대응", "SMALL": "덜 바꿈", "MEDIUM": "중간", "LARGE": "많이 바꿈"}


def recommend(results: list[LevelResult]) -> RecommendResponse:
    def on_time(r):
        ships = r.summary.ships or []
        return bool(ships) and all(s.on_time for s in ships)

    fine = [r for r in results if on_time(r)]
    if fine:
        best = min(fine, key=lambda r: (r.summary.moved, r.summary.load_time_s))
        reason = f"배가 모두 제때 떠나는 단계 가운데 옮기는 차가 가장 적습니다({best.summary.moved}대)."
    else:
        best = min(results, key=lambda r: (r.summary.load_time_s, r.summary.moved))
        hours = best.summary.load_time_s / 3600
        reason = f"제때 떠나는 단계가 없어 선적이 가장 빨리 끝나는 단계를 권합니다(기준 시각부터 {hours:.1f}시간)."
    return RecommendResponse(level=best.level, reason=f"{NAME[best.level.value]}: {reason}")
