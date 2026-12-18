# 결과 보고서 (result-report)

Jira TTN-32, GitHub #9. 명세 `docs/specs/03-screens.md`의 **결과 보고서(S-07)** 준비 작업이다. 요청 한 건의 결과로 아래 세 가지를 HTML 한 장과 CSV로 만든다.

- 생산계획 수정 (`assignments`)
- 재배치 목록 (`moves`)
- 무대응·예측값·실제값 비교

화면을 둘 곳(web/ 또는 서버)과 데이터 주소가 아직 정해지지 않았다. 그래서 어디로 옮겨도 쓸 수 있게 **의존성 없는 JavaScript 모듈**로 만들었다. `src/report.js`는 파일이나 네트워크를 건드리지 않는 순수 함수만 담고 있어서, 브라우저와 Node 어디서나 그대로 불러 쓸 수 있다. 지금 폴더(`web/result-report/`)와 브랜치 이름(`web/9-result-report`)은 임시다.

## 기준 문서

| 무엇 | 어디 |
| --- | --- |
| 입력의 모양 | `docs/specs/02-interface.md`(PR #4, e84707b)의 M5 결과 조회 응답, M6 실제값, 6.3 칸 배정과 재배치, 6.4 요약 숫자. 표기는 2절 "공통 규칙"(칸 이름은 소문자와 밑줄, 시각은 초, 단계 `NONE`·`SMALL`·`MEDIUM`·`LARGE`) |
| 화면 문구와 표 구성 | `docs/dashboard/html/f4_summary.html`(결과 요약). 그림에 남은 옛 말은 `docs/dashboard/README.md`의 "화면 문구"로 바꿨다 (미대응 → 무대응, 재이동 횟수 → 옮겨 세움, 2단계 부분 재배치 → 중간) |
| 재배치 CSV 형식 | `docs/simulation.md`의 "배치 결과 (입력)" `parking_assignment.csv`, 그리고 Unreal이 이 파일을 읽는 방식(`unreal/Source/Titanic/Core/TwinPlan.cpp`의 `FSlotAssignment::Parse`) |
| 예시 | `docs/dashboard/examples/order_result.json`, `actual.json` (develop). `docs/specs/examples/M5-order-result.json`, `M6-actual.json` (PR #4, 이 브랜치에 복사하지 않았다) |

## 쓰는 법

Node 18 이상이 필요하고, 설치할 것은 없다.

```
cd web/result-report
node cli.mjs ../../docs/dashboard/examples/order_result.json ../../docs/dashboard/examples/actual.json --out out
npm run example        # 위와 같다
npm test               # node --test
```

`out/`에 `report.html`, `comparison.csv`, `parking_assignment.csv`, `moves.csv` 네 파일이 생긴다. 실제값 파일을 빼면 실제값 칸을 비우고, 고른 단계는 추천 단계로 한다.

### 코드에서

```js
import { buildReport } from './src/report.js';

const { html, files, model } = buildReport(orderResult, actual, { generatedAt: new Date().toISOString() });
// html: 보고서 HTML 한 장 (스타일 포함, 밖의 파일이나 스크립트 없음)
// files: { 'comparison.csv': ..., 'parking_assignment.csv': ..., 'moves.csv': ... }
// model: 화면에 쓴 값만 모은 것. React 같은 다른 화면에서 직접 그릴 때 쓴다
```

어느 쪽으로 정해지든 이렇게 쓰면 된다.

- **web/에 화면을 둘 때**: 브라우저에서 `import`해 서버 응답(JSON)으로 `buildReport`를 부른다. `html`은 새 창이나 iframe에 넣고, CSV는 `Blob`으로 내려받게 한다. 로컬 서버로 띄운 브라우저(Edge)에서 예시 JSON을 불러 만들어지는 것을 확인했다.
- **서버(`backend/server`, Java)가 보고서를 줄 때**: 두 가지 방법이 있다. 이 모듈을 정적 파일로 함께 내보내 브라우저가 만들게 하거나, 서버에서 `node cli.mjs`를 불러 파일을 만든다. 다른 언어로 옮길 때는 `test/report.test.mjs`의 기대값을 그대로 옮겨 쓰면 같은 결과인지 확인할 수 있다.

## 만드는 것

### HTML 한 장

`f4_summary.html`의 결과 요약 구성을 따르고, 아래에 S-07의 두 목록을 더했다.

1. 머리: `결과 보고서`, 요청 번호(`order_id`), 기준 시각(`base_s`), 선택한 대응안(M6의 `level`), 추천(`recommendation.level`)
2. **결과 요약**
   - 큰 숫자 셋. 단축 시간(아래 "예측 …"), 배 출항, 재배치 차량(아래 "예측 …대"). 배 출항은 무대응에서 늦는 첫 배를 고르고, 늦는 배가 없으면 첫 배를 쓴다.
   - 표: 지표 · 무대응 · 예측값 · 실제값 · 예측 오차 · 무대응 대비. 줄은 선적 소요 시간, 배마다 출항, 재배치 차량, AMR 작업 시간, 옮겨 세움, AMR 이동 거리다.
3. **생산계획 수정**: 고른 단계의 `assignments`. 열은 순번, VIN, 배정 칸
4. **재배치 목록**: 고른 단계의 `moves`를 `order` 순서로. 열은 순서, VIN, 지금 칸, 옮길 칸

값을 쓰는 규칙:
- 시각은 `D+1 14:32`(하루 86400초, `backend.md`의 예), 길이는 `2시간 22분`(분 단위 반올림), 거리는 `412 km`다.
- 차이는 `+11분`, `−3회`처럼 쓰고, 0이면 `동일`이다. 무대응 대비 시간은 `… 단축` 또는 `… 늘어남`이다.
- 배 출항은 계획 시각에 맞춰 정시면 `정시`, 아니면 `D+1 22:10 · 지연`처럼 시각을 함께 쓴다(f4와 같다). 색은 정시 `#7FD6A4`, 지연 `#FF8A87`이다.
- 값이 없으면 `-`이다. 명세 예시처럼 제안 칸(`ships`, `amr_work_s`, `amr_distance_m`)이 없을 때다.
- 고른 단계의 계산이 실패했거나, 실제값 또는 무대응이 없으면 머리 아래에 한 줄로 알린다.
- 받은 값은 모두 HTML 이스케이프한다.

### CSV

UTF-8이고, 첫 줄은 제목이다. 칸 이름은 소문자와 밑줄이다. 값은 다듬지 않은 원래 단위(초, m, 대, 회)로 적는다.

| 파일 | 열 | 내용 |
| --- | --- | --- |
| `comparison.csv` | `metric,ship,none,predicted,actual,error,vs_none` | 한 줄에 지표 하나. 요약 숫자(값이 하나라도 있는 것만)와, 배마다 `planned_s`, `expected_s`, `on_time` 줄이 있다. `error`는 실제값 − 예측값, `vs_none`은 실제값 − 무대응 |
| `parking_assignment.csv` | `seq,vin,slot` | 생산계획 수정. `docs/simulation.md`의 배치 결과 형식(`seq,slot` 또는 `vin,slot`)이다. 두 열을 다 두는데, Unreal은 `vin`이 있으면 `vin`으로, 비었으면 `seq`로 차를 찾는다 |
| `moves.csv` | `vin,slot,from_slot,order` | 재배치 목록. parking_assignment 형식인 `vin,slot`에 `from_slot`과 `order`를 붙였다. `slot`은 옮길 칸(명세의 `to_slot`)이다. Unreal은 열을 이름으로 찾으므로 붙인 열이 있어도 읽힌다 |

## 테스트

`npm test`(`node --test`), 19개.

| 파일 | 보는 것 |
| --- | --- |
| `test/report.test.mjs` | dashboard 예시로 만든 HTML의 큰 숫자, 표 머리와 줄, 목록을 확인한다. 표의 숫자가 f4 그림의 숫자와 같은지 본다. 쓰지 않는 말(미대응, 재이동 등)이 없는지, 밖의 파일 없이 한 장으로 열리는지, 값이 이스케이프되는지도 본다. CSV 세 개의 제목과 값, Unreal의 배치 결과 읽기 규칙으로 읽히는지, 따옴표 처리도 확인한다. 실제값이 없을 때, 계산이 실패한 단계를 골랐을 때, 무대응을 골랐을 때, 틀린 입력도 다룬다. 명세 예시 M5, M6으로도 만들어 본다 |
| `test/cli.test.mjs` | CLI가 네 파일을 쓰는지, 틀린 입력에 0이 아닌 값으로 끝나는지 |

명세 예시는 `SPEC_EXAMPLES_DIR` → 작업 폴더의 `docs/specs/examples/` → git의 `SPEC_REF`(기본 `origin/docs/specs,e84707b`) 차례로 찾는다. 셋 다 없으면 그 테스트만 건너뛰므로, `git fetch origin`을 해 두어야 한다.

## 정하지 못한 것

| 항목 | 지금 | 누구와 |
| --- | --- | --- |
| 폴더와 화면 위치 | web/ 또는 서버 가운데 정해지지 않아 `web/result-report/`에 임시로 두었다. 브랜치 이름 `web/9-result-report`도 임시다. 서버로 가면 `backend/` 아래로 옮기고 브랜치 종류도 `backend`가 맞다 | 지우 |
| 데이터 주소 | 03-screens.md: "주소와 모양은 정하는 중"이다. 입력은 M5(`GET /api/orders/{order_id}`)와 M6이라고 보았다. 그런데 명세에는 **실제값을 되돌려 받는 조회가 없다**. M6은 `POST /api/orders/{order_id}/actual`로 보내기만 한다. 보고서를 서버 데이터로 만들려면 M5에 실제값을 넣거나, 조회 주소를 따로 둬야 한다 | 지우 |
| 보고서를 내려주는 주소 | S-07은 "HTML 한 장과 CSV로 내려준다"고만 한다. 서버가 HTML을 만들어 줄지, 브라우저가 이 모듈로 만들지는 정해지지 않았다 | 지우 |
| 재원 님 CSV와 겹치는지 | f4 그림에 Unreal의 `실제값 CSV 내보내기` 버튼이 있다. 그 CSV와 `comparison.csv`가 같은 일을 할 수 있다. 또 `parking_assignment.csv`는 Unreal이 읽는 입력 파일과 이름, 형식이 같다. 한쪽 형식으로 맞출지, 이름을 나눌지 정해야 한다 | 재원 |
| `moves.csv`의 `slot` 열 | parking_assignment 형식에 맞추느라 옮길 칸을 명세의 `to_slot`이 아니라 `slot`이라고 불렀다 | 재원 |
| `comparison.csv`의 모양 | 한 줄에 지표 하나(긴 모양)로 제안한다. 엑셀에서 보기 좋은 넓은 모양이 나은지는 쓰는 사람이 정한다 | 재원, 우린 |
| 칸 이름의 열 자릿수 | 명세 예시는 `B4-12-8`처럼 두 자리로도 쓰는데, Unreal은 세 자리(`B4-012-8`)만 찾는다. 보고서는 받은 이름을 그대로 쓴다 | 지우, 재원 |
| 엑셀용 BOM | 지금 CSV는 영문과 숫자만 들어 있어 BOM 없이 쓴다. 한글 값이 들어가면 엑셀용 BOM이 필요할 수 있다. Unreal은 BOM이 있어도 읽는다 | - |
| f4와 다른 곳 | f4의 "선적 완료 시각"은 데이터에 없다(`load_time_s`는 소요 시간이다). 그래서 "선적 소요 시간"으로 바꿨다. 재배치 차량 카드의 "전체 8,642대 중 2.5%"는 전체 대수가 M5에 없어서 "예측 …대"로 바꿨다. 머리의 시나리오 이름과 이벤트(예: A4 사용 불가 6시간)는 M5와 M6에 없어서 뺐다. 서버 저장 표시와 버튼(실제값 CSV 내보내기, 다른 대응안으로 다시 실행, 새 시나리오)은 Unreal 화면의 조작이라 넣지 않았다 | 재원 |
| 단계 실패 때의 보고서 | 일부 단계가 실패했을 때 요청의 상태와 추천 여부가 명세에서 아직 열려 있다(04-open-questions). 보고서는 고른 단계가 실패했으면 그렇게 적고 목록을 비운다 | 지우, 연창 |
