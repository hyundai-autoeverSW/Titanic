# 결과 보고서 (result-report)

Jira TTN-32, GitHub #9. 명세 `docs/specs/03-screens.md`의 **결과 보고서(S-07)**다. 요청 한 건의 결과로 아래 세 가지를 보여 주고, HTML과 CSV로 내려받게 한다.

- 생산계획 수정 (`assignments`)
- 재배치 목록 (`moves`)
- 무대응·예측값·실제값 비교

**web/의 정적 페이지(HTML + JS)**다(2026-12-18 지우 님 답). 서버는 JSON만 준다. 보고서 HTML을 만드는 일과 CSV 내려받기는 모두 브라우저에서 한다. 빌드 단계와 의존성은 없다.

## 기준 문서

| 무엇 | 어디 |
| --- | --- |
| 입력의 모양 | `docs/specs/02-interface.md`(PR #4, e84707b)의 M5 결과 조회 응답, M6 실제값, 6.4 요약 숫자. 표기는 2절 "공통 규칙"(칸 이름은 소문자와 밑줄, 시각은 초, 단계 `NONE`·`SMALL`·`MEDIUM`·`LARGE`) |
| 실제값의 자리 | 지우 님 안내: `GET /api/orders/{order_id}` 응답에 `actual` 칸(`level`, `summary`, 기록 전에는 `null`)이 더해진다 |
| 재배치와 칸 배정 CSV | develop의 `docs/dashboard/api.md` "재배치 `moves[]`와 칸 배정 `assignments[]`" |
| 화면 문구와 표 구성 | `docs/dashboard/html/f4_summary.html`(결과 요약). 그림에 남은 옛 말은 `docs/dashboard/README.md`의 "화면 문구"로 바꿨다 (미대응 → 무대응, 재이동 횟수 → 옮겨 세움, 2단계 부분 재배치 → 중간) |
| 예시 | `docs/dashboard/examples/order_result.json`, `actual.json` (develop). `docs/specs/examples/M5-order-result.json`, `M6-actual.json` (PR #4, 이 브랜치에 복사하지 않았다) |

## 띄우기

브라우저는 `file://`로 연 페이지에서 모듈과 `fetch`를 막는다. 그래서 정적 서버로 띄운다. 확인용 서버 `serve.mjs`는 저장소 맨 위를 내보내므로, 기본 설정의 예시 JSON까지 읽힌다. Node 18 이상이 필요하고 설치할 것은 없다.

```
cd web/result-report
npm run serve          # 8000번부터 비어 있는 포트로. 포트를 정하려면 npm run serve -- 8800
```

터미널에 나온 주소(보통 `http://127.0.0.1:8000/web/result-report/`)를 브라우저에서 연다. 8000번을 다른 프로그램이 쓰고 있으면 8001번처럼 다음 포트로 띄우고 그 주소를 알려 준다. 위쪽 버튼으로 `HTML 내보내기`, `비교 CSV 내보내기`, `생산계획 수정 CSV 내보내기`, `재배치 목록 CSV 내보내기`를 할 수 있다. 내려받는 파일 이름 앞에는 요청 번호가 붙는다.

배포할 때는 이 폴더를 어느 정적 서버에 올려도 된다. `serve.mjs`, `cli.mjs`, `test/`는 확인용이라 올리지 않아도 된다.

## 설정: 데이터 주소 하나

`config.js`의 `DATA_URL` 하나만 바꾼다.

| 값 | 읽는 것 |
| --- | --- |
| 목록 `[결과 조회 응답, 실제값]` | 두 주소를 읽는다. **지금의 기본값**이고, `docs/dashboard/examples/order_result.json`과 `actual.json`이다 |
| 문자열 하나 | 그 주소 하나만 읽는다. 응답에 `actual` 칸이 들어 있다고 보고, 칸이 `null`이거나 없으면 실제값 기록 전이다 |

- 주소 안의 `{order_id}`는 페이지 주소의 `?order_id=` 값으로 바뀐다. 상대 주소는 이 페이지 기준이다.
- 서버가 생기면 `'/api/orders/{order_id}/report'`처럼 바꾼다. 이 주소의 이름은 임시이고, 모양은 아직 정해지지 않았다.
- 페이지는 `http://.../web/result-report/?order_id=...`로 연다.

## 화면

`f4_summary.html`의 결과 요약 구성을 따르고, 아래에 S-07의 두 목록을 더했다.

1. 머리: `결과 보고서`, 요청 번호(`order_id`), 기준 시각(`base_s`), 선택한 대응안(`actual.level`), 추천(`recommendation.level`)
2. **결과 요약**
   - 큰 숫자 셋. 단축 시간(아래 "예측 …"), 배 출항, 재배치 차량(아래 "예측 …대"). 배 출항은 무대응에서 늦는 첫 배를 고르고, 늦는 배가 없으면 첫 배를 쓴다.
   - 표: 지표 · 무대응 · 예측값 · 실제값 · 예측 오차 · 무대응 대비. 줄은 선적 소요 시간, 배마다 출항, 재배치 차량, AMR 작업 시간, 옮겨 세움, AMR 이동 거리다.
3. **생산계획 수정**: 고른 단계의 `assignments`. 열은 순번, VIN, 배정 칸
4. **재배치 목록**: 고른 단계의 `moves`를 `order` 순서로. 열은 순서, VIN, 지금 칸, 옮길 칸

**실제값 기록 전**: `actual`이 `null`이거나 없을 때다.
- 머리 아래에 `실제값 기록 전`이라고 적는다. 큰 숫자 셋과 표의 실제값 칸에는 `기록 전`, 예측 오차와 무대응 대비에는 `-`를 쓴다.
- 고른 단계는 추천 단계로 하고, 무대응과 예측값, 두 목록은 그대로 보인다.

그 밖에 모자란 경우:
- 고른 단계의 계산이 실패했거나 무대응이 없으면 머리 아래에 한 줄로 알린다.
- 값이 없는 칸은 `-`다. 명세 예시처럼 제안 칸(`ships`, `amr_work_s`, `amr_distance_m`)이 없을 때다.
- 데이터를 읽지 못하면 이유를 적은 화면을 보인다. 예: `HTTP 404`, 연결 안 됨, JSON 아님, `?order_id=` 없음.

색: 흰 배경이다. f4(Unreal 화면 위에 얹는 어두운 패널)와 배치, 강조색 선 `#FFB300`은 같다. 흰 바탕에서 읽히도록 글자색은 짙게 바꿨다.
- 제목: `#9A6700`
- 보조 글자: `#5F6B7A`
- 정시: `#1B7F4B`, 지연: `#C62828`

값을 쓰는 규칙:
- 시각은 `D+1 14:32`(하루 86400초, `backend.md`의 예), 길이는 `2시간 22분`(분 단위 반올림), 거리는 `412 km`다.
- 차이는 `+11분`, `−3회`처럼 쓰고, 0이면 `동일`이다. 무대응 대비 시간은 `… 단축` 또는 `… 늘어남`이다.
- 배 출항은 계획 시각에 맞춰 정시면 `정시`, 아니면 `D+1 22:10 · 지연`처럼 시각을 함께 쓴다(f4와 같다).
- 받은 값은 모두 HTML 이스케이프한다.

## CSV

UTF-8이고, 첫 줄은 제목이다. 칸 이름은 소문자와 밑줄이다.

| 파일 | 열 | 내용 |
| --- | --- | --- |
| `moves.csv` (재배치 목록) | `order,vin,from_slot,to_slot` | `api.md`의 `moves[]` 그대로, `order` 순서다 |
| `assignments.csv` (생산계획 수정) | `vin,slot` 또는 `seq,slot` | `api.md`의 `assignments[].vin 또는 seq, slot`이다. `docs/simulation.md`의 `parking_assignment.csv`와 같은 내용이고 제목도 같다. 모두 `vin`이 있으면 `vin,slot`, 모두 `seq`만 있으면 `seq,slot`이다. 섞여 있으면 `vin,seq,slot`인데, 이것도 Unreal이 읽는다(`vin`이 있으면 `vin`으로, 비었으면 `seq`로 찾는다) |
| `comparison.csv` (비교) | `metric,ship,none,predicted,actual,error,vs_none` | 한 줄에 지표 하나. 요약 숫자(값이 하나라도 있는 것만)와, 배마다 `planned_s`, `expected_s`, `on_time` 줄이 있다. 값은 원래 단위(초, m, 대, 회)이고, `error`는 실제값 − 예측값, `vs_none`은 실제값 − 무대응이다. 실제값 기록 전이면 `actual`, `error`, `vs_none`이 빈다 |

## 파일

| 파일 | 하는 일 |
| --- | --- |
| `index.html` | 보고서 페이지 |
| `config.js` | 데이터 주소 `DATA_URL` |
| `src/app.js` | 페이지 동작: 읽기, 그리기, 내려받기 |
| `src/load.js` | 설정대로 JSON 읽기. `fetch`를 밖에서 받는다 |
| `src/report.js` | 보고서 HTML과 CSV를 만드는 순수 함수. 브라우저와 Node 어디서나 돈다 |
| `serve.mjs` | 확인용 정적 서버 (배포용 아님) |
| `cli.mjs` | 같은 모듈로 파일을 만들어 보는 도구. `npm run example` → `out/` |

## 테스트

`npm test`(`node --test`), 28개.

| 파일 | 보는 것 |
| --- | --- |
| `test/report.test.mjs` | 아래 "보고서 테스트" 참고 |
| `test/load.test.mjs` | 기본 설정이 예시 두 파일을 가리키는지, 두 주소와 한 주소(`actual` 칸, `null`)로 읽기, `{order_id}` 바꾸기, 읽기 실패 때의 이유, 확인용 서버 |
| `test/cli.test.mjs` | CLI가 네 파일을 쓰는지, `actual` 칸을 쓰는지, 틀린 입력 |

보고서 테스트(`test/report.test.mjs`)가 보는 것:
- dashboard 예시로 만든 HTML: 표의 숫자가 f4 그림의 숫자와 같은지(2시간 15분 단축, +11분, −244회, −94 km 등)
- 쓰지 않는 말(미대응, 재이동 등)이 없는지, 밖의 파일 없이 한 장으로 열리는지, 값이 이스케이프되는지
- CSV 세 개의 제목과 값. 생산계획 수정 CSV가 Unreal의 배치 결과 읽기 규칙으로 읽히는지
- 실제값을 `actual` 칸에서 읽는지, 실제값 기록 전, 실패한 단계, 무대응 선택, 틀린 입력
- 명세 예시 M5, M6으로 만들기

명세 예시는 `SPEC_EXAMPLES_DIR` → 작업 폴더의 `docs/specs/examples/` → git의 `SPEC_REF`(기본 `origin/docs/specs,e84707b`) 차례로 찾는다. 셋 다 없으면 그 테스트만 건너뛰므로, `git fetch origin`을 해 두어야 한다.

브라우저 확인: `serve.mjs`로 띄운 페이지를 Edge(헤드리스)로 열어 확인했다.
- 기본 설정: 보고서와 내보내기 버튼 네 개가 나온다.
- `actual: null`: "실제값 기록 전"으로 그려진다.
- `{order_id}` 없음: 이유를 적은 화면이 나온다.

## 정할 것

| 항목 | 지금 | 누구와 |
| --- | --- | --- |
| 재원 님 결과 요약 CSV와 같은 파일인지 | f4 그림에 Unreal의 `실제값 CSV 내보내기` 버튼이 있다. 그 CSV와 `comparison.csv`가 같은 파일이어야 하는지 정해지지 않았다. 같게 하면 열 이름과 모양(지금은 한 줄에 지표 하나)을 맞춘다 | 재원 |
| 보고서 데이터 주소의 이름과 모양 | `GET /api/orders/{order_id}/report`(이름 임시). 모양이 정해지기 전까지는 결과 조회 응답(M5)에 `actual` 칸이 더해진 모양이라고 보았다. 모양이 다르면 `src/load.js`에서 맞춘다 | 지우 |
| 칸 이름의 열 자릿수 | 명세 예시는 `B4-12-8`처럼 두 자리로도 쓰는데, Unreal은 세 자리(`B4-012-8`)만 찾는다. 보고서와 CSV는 받은 이름을 그대로 쓴다 | 지우, 재원 |
| 엑셀용 BOM | 지금 CSV는 영문과 숫자만 들어 있어 BOM 없이 쓴다. 한글 값이 들어가면 엑셀용 BOM이 필요할 수 있다. Unreal은 BOM이 있어도 읽는다 | - |
| f4와 다른 곳 | f4의 "선적 완료 시각"은 데이터에 없다(`load_time_s`는 소요 시간이다). 그래서 "선적 소요 시간"으로 바꿨다. 재배치 차량 카드의 "전체 8,642대 중 2.5%"는 전체 대수가 응답에 없어서 "예측 …대"로 바꿨다. 머리의 시나리오 이름과 이벤트(예: A4 사용 불가 6시간)는 응답에 없어서 뺐다. 서버 저장 표시, 다른 대응안으로 다시 실행, 새 시나리오는 Unreal 화면의 조작이라 넣지 않았다 | 재원 |
| 단계 실패 때의 보고서 | 일부 단계가 실패했을 때 요청의 상태와 추천 여부가 명세에서 아직 열려 있다(04-open-questions). 보고서는 고른 단계가 실패했으면 그렇게 적고 목록을 비운다 | 지우, 연창 |

정해진 것(2026-12-18):
- 화면은 web/의 정적 페이지로 둔다.
- 실제값은 결과 조회 응답의 `actual` 칸으로 온다.
- 재배치와 칸 배정 CSV는 `api.md` 기준으로 쓴다(재배치 `order,vin,from_slot,to_slot`, 칸 배정은 `vin` 또는 `seq`와 `slot`).
