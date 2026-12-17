"""시뮬레이션 모드가 읽는 생산계획서의 본보기를 만든다.

    python Tools/sim/make_plan.py [대수]      기본 960 (택트 60초로 16시간)

결과는 Content/Data/sim/production_plan.csv. 대수는 EV 공장 기준이고 나머지 다섯 공장은 같은 시간 동안 나오는 만큼 넣는다.
같은 공장 안에서는 줄 순서가 그 공장을 나오는 차례다. plan_off_s 는 공장을 나오기로 한 시각(초)이다.
실제 계획서가 생기면 같은 제목 줄로 이 파일을 바꿔 넣으면 된다 (형식은 docs/simulation.md).
"""
import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "Content" / "Data" / "sim" / "production_plan.csv"

# 지역별 비중과 그 지역으로 가는 배. 값은 가정이다.
REGIONS = [("미국", 0.5, "S1"), ("유럽", 0.3, "S2"), ("중동", 0.2, "S2")]
SHIP_ROOM = 1452                                     # 배 한 척에 싣는 대수 (docs/simulation.md 의 선적)
# 공장, 차종, 차 한 대가 나오는 간격(초), VIN 앞 여덟 자리. Tools/layout/yard.py 의 FACTORIES 와 같은 값이다.
FACTORIES = [("EV", "GV90", 60.0, "KMTGV9EA"), ("F1", "아이오닉 5", 150.0, "KMHKM81A"), ("F2", "GV80", 170.0, "KMUHB81B"),
             ("F3", "투싼", 190.0, "KMHJB81A"), ("F4", "팰리세이드", 160.0, "KMHR381A"), ("F5", "G80", 180.0, "KMTGB41B")]
COLORS = ["세이셸 베이지", "소노란 네이비", "우유니 화이트", "바에나 그린", "세빌 실버", "벨라 버건디", "타우포 그레이",
          "카프리 블루", "자이푸르 로즈", "비크 블랙", "코모 블루", "마칼루 그레이", "카디프 그린"]
FIRST_SERIAL = 1000                                  # 공장마다 첫 차의 일련번호 (TwinVehicleLog.h 의 FVinRule)
VIN_VALUE = dict(zip("ABCDEFGHJKLMNPRSTUVWXYZ", [1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 7, 9, 2, 3, 4, 5, 6, 7, 8, 9])) | {str(d): d for d in range(10)}
VIN_WEIGHT = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]


def vin(head, serial):
    """앞 여덟 자리 + 검증 숫자 + 연식 T + 공장 U + 일련번호 여섯 자리. TwinVehicleLog.cpp 의 MakeVin 과 같은 규칙이다."""
    text = f"{head}0TU{serial:06d}"
    rest = sum(VIN_VALUE[c] * w for c, w in zip(text, VIN_WEIGHT)) % 11
    return text[:8] + ("X" if rest == 10 else str(rest)) + text[9:]


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 960           # 택트 60 초로 16 시간 (8 시간 2교대)
    rng = random.Random(90)
    rows = []
    for factory, model, takt, head in FACTORIES:
        want, made = max(1, round(count * FACTORIES[0][2] / takt)), 0
        while made < want:
            # 같은 지역 차는 몇 대씩 이어서 나온다
            region, _, ship = rng.choices(REGIONS, weights=[r[1] for r in REGIONS])[0]
            for _ in range(rng.randint(2, 9)):
                if made == want:
                    break
                rows.append([factory, vin(head, FIRST_SERIAL + made), model, rng.choice(COLORS), region, ship, round(made * takt)])
                made += 1
    # 공장을 나오는 시각 순서로 번호를 매긴다. 같은 공장 안의 차례는 그대로다
    rows.sort(key=lambda r: r[-1])
    rows = [[i + 1] + r for i, r in enumerate(rows)]
    for ship in sorted({r[2] for r in REGIONS}):
        loaded = sum(1 for r in rows if r[6] == ship)
        if loaded > SHIP_ROOM:
            sys.exit(f"{ship} 에 {loaded}대가 잡혀 한 척({SHIP_ROOM}대)을 넘는다. 대수를 줄인다")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["seq", "factory", "vin", "model", "color", "region", "ship", "plan_off_s"])
        w.writerows(rows)
    share = {r[0]: sum(1 for row in rows if row[5] == r[0]) for r in REGIONS}
    print(f"생산계획서 {len(rows)}대 -> {OUT.relative_to(ROOT)}  " + "  ".join(f"{k} {v}" for k, v in share.items()))


if __name__ == "__main__":
    main()
