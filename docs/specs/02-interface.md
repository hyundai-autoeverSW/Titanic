# 인터페이스 명세

> 상태: 초안. 팀이 합의한 문서가 아니다. "제안"이라고 적힌 칸은 담당자 확인 전이다. [문서 목록](README.md)

Unreal, 서버, 계산 서버가 주고받는 것을 정한다. 세 곳이 서로를 기다리지 않고 따로 만들 수 있게 하는 계약이다. 생산계획서, 칸, 차량 기록의 형식은 재원의 [`docs/simulation.md`](../simulation.md)와 [`docs/yard.md`](../yard.md)가 기준이고, 이 문서는 그 이름과 단위를 그대로 쓴다. 둘이 다르면 그쪽이 맞다.

Unreal이 이 명세를 화면에서 어떻게 쓰는지, 값의 범위, 재배치 조건, 요약 숫자를 재는 방법은 재원의 [`docs/dashboard/api.md`](../dashboard/api.md)와 [`backend.md`](../dashboard/backend.md)에 있다. 주소와 칸 이름은 이 문서가 기준이고, 대시보드 문서는 이 문서를 따른다(2026-12-18 재원과 합의).

## 1. 흐름

```mermaid
sequenceDiagram
  participant U as Unreal
  participant S as 서버
  participant C as 계산 서버
  U->>S: M1 비교 요청 (POST /api/orders)
  S-->>U: M2 접수 (202)
  loop 단계마다 (NONE, SMALL, MEDIUM, LARGE)
    S->>C: M3 계산 요청 (POST /evaluate)
    C-->>S: M4 계산 결과
  end
  S->>C: M7 추천 요청 (POST /recommend)
  C-->>S: M8 추천
  U->>S: 결과 조회 (GET /api/orders/{id})
  S-->>U: M5 결과
  Note over U: 고른 단계로 이어서 재생
  U->>S: M6 실제값 (POST /api/orders/{id}/actual)
```

Unreal은 계산 서버를 직접 부르지 않는다. 계산 서버의 주소는 바깥에 열지 않는다.

계산이 금방 끝나면 M2 없이 M1의 응답으로 M5를 바로 돌려줄 수 있다. 계산 한 번의 시간을 잰 뒤에 정한다.

## 2. 공통 규칙

| 항목 | 규칙 | 근거 |
| --- | --- | --- |
| 형식 | JSON, UTF-8 | |
| 칸 이름 | 소문자와 밑줄 (`start_s`, `next_seq`처럼) | 재원의 CSV 제목과 맞춤. 제안 |
| 시각 | 시뮬레이션 시각, **초**. 계획의 첫 차가 0. 이름 끝에 `_s` | `base_s`, `time_s` |
| 차 | `vin`. 계획서 순번이 필요하면 `seq` | 생산계획서 |
| 칸 | 칸 번호 `구역-열-칸` (예: `B3-117-5`) | `yard.md` |
| 배 | `S1`, `S2` | 생산계획서의 `ship` |
| 지역 | `미국`, `유럽`, `중동` | 생산계획서의 `region` |
| 칸 상태 | `empty`, `reserved`, `occupied` | `yard_slots.csv` |
| 차량 상태 | `ON_LINE`, `FINISHED`, `IN_TRANSIT`, `PARKED`, `LOADING`, `LOADED` | `yard.md` |
| 번호 | `order_id`, `job_id`는 UUID | 추측해서 남의 결과를 열지 못하게 |
| 단계 | `NONE` 무대응, `SMALL` 덜 바꿈, `MEDIUM` 중간, `LARGE` 많이 바꿈 | |

## 3. 서버 API (Unreal이 부른다)

| 방식 | 주소 | 하는 일 | 보내는 것 | 돌아오는 것 |
| --- | --- | --- | --- | --- |
| POST | `/api/orders` | 비교 요청 접수 | M1. 머리말 `Idempotency-Key` | 202, M2 |
| GET | `/api/orders/{order_id}` | 진행 상태와 결과 | 없음 | 200, M5 |
| POST | `/api/orders/{order_id}/jobs/{job_id}/attempts` | 실패한 단계를 다시 계산 | 없음 | 202 |
| POST | `/api/orders/{order_id}/actual` | 고른 단계와 끝까지 돌린 뒤의 실제값 | M6 | 200 |

### 응답 번호

번호의 뜻은 모든 주소에 같다.

| 번호 | 뜻 |
| --- | --- |
| 200 | 조회, 기록 성공 |
| 202 | 접수됨. 결과는 조회로 |
| 400 | 양식이 틀리거나 값이 범위를 벗어남 |
| 404 | 그런 번호가 없음 |
| 409 | 지금 상태로는 할 수 없음. 어떤 경우인지는 아래 주소별 표 |
| 429 | 기다리는 작업이 `JOB_QUEUE_MAX`를 넘음. 머리말 `Retry-After: 5`를 붙인다 |
| 500 | 서버 내부 오류 |

4xx와 500의 본문은 모두 아래 오류 본문이다. 500의 `INTERNAL`과 다시 계산(`attempts`)은 TTN-29로 만드는 중이다(12/19).

주소별 표의 "Unreal" 칸은 `develop` e6e47e0(12/19 08:40)의 Unreal 코드(`unreal/Source/Titanic/Dashboard/DashOrder.cpp`, `DashResult.cpp`)가 실제로 하는 일이다. 625d158부터 Unreal은 서버가 번호를 보내면 가짜 응답으로 바꾸지 않고, 연결이 안 되거나 답이 없을 때만 가짜 응답을 쓴다.

#### `POST /api/orders`

| 번호 | 언제 | 본문 | Unreal |
| --- | --- | --- | --- |
| 202 | 접수함. 같은 `Idempotency-Key`로 같은 내용이 다시 오면 새로 만들지 않고 처음의 202와 M2를 그대로 돌려준다 | M2 | 조회를 시작한다 |
| 400 | `Idempotency-Key` 머리말이나 꼭 있어야 할 칸이 없음(`MISSING_FIELD`), 값이 틀림(`INVALID_FIELD`) | 오류 | 요청을 실패로 두고 대응안 카드 넷에 `요청 실패 · 계산하지 않음`, 오류 문구로 `message`를 보인다 |
| 409 | 같은 `Idempotency-Key`로 다른 내용이 옴(`CONFLICT`) | 오류 | 400과 같다 |
| 429 | 기다리는 작업이 너무 많음(`QUEUE_FULL`) | 오류 | `Retry-After`초(1~30초) 뒤 같은 키로 다시 보낸다. 다섯 번째에도 429면 400과 같다 |
| 404 | 주소가 틀렸을 때만 난다(`NOT_FOUND`) | 오류 | 400과 같다 |
| 500 | 서버 내부 오류(`INTERNAL`) | 오류 | 400과 같고, 오류 문구는 `서버 오류 (500): ` 뒤에 `message` |
| 번호 없음 | 연결이 안 되거나 5초 안에 답이 없음 | | 가짜 응답을 쓴다 |

#### `GET /api/orders/{order_id}`

| 번호 | 언제 | 본문 | Unreal |
| --- | --- | --- | --- |
| 200 | 조회함. 계산 중이어도 200이고, 진행은 본문의 `status`로 본다 | M5 | 단계 카드를 채우고, `DONE`이 될 때까지 1초마다 조회한다 |
| 400 | `order_id`가 UUID 모양이 아님(`INVALID_FIELD`) | 오류 | 무시하고 계속 조회한다. 30초가 지나면 끝나지 않은 카드를 실패로 보인다 |
| 404 | 그런 요청이 없음(`NOT_FOUND`) | 오류 | 400과 같다 |
| 500 | 서버 내부 오류(`INTERNAL`) | 오류 | `서버 오류 (500). 다시 묻는 중`을 보이고 계속 조회한다. `message`는 보이지 않는다 |

#### `POST /api/orders/{order_id}/jobs/{job_id}/attempts`

마지막 시도가 `FAILED`인 단계만 다시 계산한다. 기존 시도는 두고 `attempt_no`가 하나 큰 시도를 `QUEUED`로 만든다(7절). Unreal은 이 주소의 응답을 읽지 않는다. 보내자마자 그 카드를 대기로 바꾸고 조회를 다시 시작하며, 실제 상태는 다음 조회(M5)로 바로잡힌다.

| 번호 | 언제 | 본문 |
| --- | --- | --- |
| 202 | 새 시도를 만듦 | `{"job_id": "…", "attempt_no": 2, "status": "QUEUED"}` |
| 400 | `order_id`나 `job_id`가 UUID 모양이 아님(`INVALID_FIELD`) | 오류 |
| 404 | 그런 요청이 없거나, 그 요청의 단계가 아님(`NOT_FOUND`) | 오류 |
| 409 | 마지막 시도가 아직 `QUEUED`·`RUNNING`, 이미 `DONE`, 실제값이 기록된 요청, 같은 단계에 동시에 두 번 옴(`CONFLICT`) | 오류 |
| 429 | 기다리는 작업이 너무 많음(`QUEUE_FULL`) | 오류 |
| 500 | 서버 내부 오류(`INTERNAL`) | 오류 |

#### `POST /api/orders/{order_id}/actual`

| 번호 | 언제 | 본문 | Unreal |
| --- | --- | --- | --- |
| 200 | 저장함 | 없음 | 결과 요약에 `서버 저장 완료` |
| 409 | 이미 실제값이 기록됨. 같은 값이 다시 와도 409(`CONFLICT`) | 오류 | 200과 같다 |
| 400 | `level`이나 `summary`의 칸이 없음(`MISSING_FIELD`), 틀림(`INVALID_FIELD`) | 오류 | `서버 저장 실패 (응답 400)` |
| 404 | 그런 요청이 없음(`NOT_FOUND`) | 오류 | 400과 같다 |
| 500 | 서버 내부 오류(`INTERNAL`) | 오류 | 400과 같다 |

#### 모든 주소

주소나 방식이 틀린 요청(없는 주소, POST 자리에 GET, 받을 수 없는 `Content-Type` 등)도 번호는 그대로 두고 본문만 오류 본문으로 준다. 404는 `NOT_FOUND`, 나머지는 `INVALID_FIELD`이고 `field`는 `null`이다.

### 오류 본문

```json
{ "code": "INVALID_FIELD", "message": "events[0].amount 는 0 이상 1 이하여야 한다", "field": "events[0].amount" }
```

`message`는 Unreal 화면에 그대로 나오므로 한국어 한 문장으로 쓴다. 칸과 관계없는 오류는 `field`가 `null`이다.

| `code` | 번호 | 뜻 |
| --- | --- | --- |
| `INVALID_FIELD` | 400 | 칸 하나가 틀림. `field`에 어느 칸인지 |
| `MISSING_FIELD` | 400 | 꼭 있어야 할 칸이 없음 |
| `NOT_FOUND` | 404 | 번호가 없음 |
| `CONFLICT` | 409 | 지금 상태로는 할 수 없음. 어떤 경우인지는 `message`로 |
| `QUEUE_FULL` | 429 | 기다리는 작업이 너무 많음 |
| `INTERNAL` | 500 | 예상하지 못한 서버 오류. `message`는 "서버에서 오류가 났습니다. 잠시 뒤 다시 시도해 주세요."이고, 예외 내용은 본문에 넣지 않고 서버 로그에만 남긴다 |

## 4. 계산 서버 API (서버가 부른다)

| 방식 | 주소 | 하는 일 | 보내는 것 | 돌아오는 것 |
| --- | --- | --- | --- | --- |
| POST | `/evaluate` | 단계 하나를 계산. 비교 요청 한 건에 네 번 부른다 | M3 | 200, M4 |
| POST | `/recommend` | 네 결과 가운데 하나를 추천 | M7 | 200, M8 |
| POST | `/plan` | 생산계획 수정본 (C-10, 우린). 서버는 부르지 않는다 | 확인 못 함 | 확인 못 함 |
| GET | `/health` | 살아 있는지 | 없음 | 200 |

`SCORER_TOKEN`이 설정돼 있으면 서버는 `X-Scorer-Token` 머리말을 붙이고, 계산 서버는 맞지 않으면 401로 답한다.

| 계산 서버의 답 | 서버가 하는 일 |
| --- | --- |
| 200 | 결과 저장. 단계는 `DONE` |
| 400, 401, 500 | `FAILED`, `SCORER_ERROR`. 계산 서버 오류 본문의 `code`(예: 칸 구조가 다르면 `LAYOUT_MISMATCH`)는 로그에 남긴다 |
| 503 (바쁨) | 잠시 뒤 다시 보냄. 횟수 상한은 정해지지 않았다 |
| `SCORER_TIMEOUT_S`(10초, 아래 8절) 안에 답 없음 | `FAILED`, `TIMEOUT` |
| 연결 안 됨 | `FAILED`, `SCORER_UNREACHABLE` |

## 5. 메시지

예시 파일의 VIN은 병합되지 않고 닫힌 PR #3의 생산계획서 본보기(2,666대)에서 가져왔다. `develop`의 본보기(1,333대)는 `vin` 칸이 비어 있어 Unreal이 공장의 규칙과 순번으로 VIN을 만든다. 같은 VIN이 나오는지는 확인하지 않았다. 시각, 요약 숫자, 칸 번호는 지어낸 값이다.

### M1 비교 요청 · [예시](examples/M1-compare-request.json)

| 칸 | 형 | 필수 | 뜻 | 검사 |
| --- | --- | --- | --- | --- |
| `base_s` | 수 | 예 | 기준 시각. 이벤트를 누른 순간 | 0 이상 |
| `yard` | 대기장 상태 | 예 | 아래 6.2 | |
| `events` | 이벤트 목록 | 예 | 아래 6.1 | 1개 이상 |

### M2 접수 응답 · [예시](examples/M2-accepted.json)

| 칸 | 형 | 뜻 |
| --- | --- | --- |
| `order_id` | UUID | 요청 번호 |
| `status` | 상태 | 처음에는 `QUEUED` |
| `jobs` | 목록 | 단계마다 `job_id`, `level` |

### M3 계산 요청 · [예시](examples/M3-evaluate-request.json)

M1의 `base_s`, `yard`, `events`에 `level`(계산할 단계) 하나를 더한다.

### M4 계산 결과 · [예시](examples/M4-evaluate-response.json)

| 칸 | 형 | 뜻 |
| --- | --- | --- |
| `level` | 단계 | 받은 그대로 |
| `summary` | 요약 숫자 | 아래 6.4 |
| `assignments` | 칸 배정 목록 | 아래 6.3. `NONE`은 기본 규칙을 따르므로 비울 수 있다 |
| `moves` | 재배치 목록 | 아래 6.3. `NONE`은 빈 목록 |
| `robots` | 로봇 배분 | 아래 6.3. 선택. `NONE`에는 넣지 않는다 (12/21 재원) |
| `scorer_version` | 글자 | 계산 서버의 버전 (커밋 번호 등) |
| `elapsed_ms` | 수 | 계산에 걸린 시간 |

### M5 결과 조회 응답 · [예시](examples/M5-order-result.json)

| 칸 | 형 | 뜻 |
| --- | --- | --- |
| `order_id`, `base_s` | | 요청 그대로 |
| `status` | 상태 | 단계들의 상태에서 계산한다. 아래 7 |
| `jobs` | 목록 | 단계마다 `job_id`, `level`, `status`, 끝났으면 `summary`와 `assignments`, `moves`, 계산 서버가 주었으면 `robots`, 실패했으면 `failure_reason` |
| `recommendation` | | 네 단계가 끝난 뒤 채워진다. `level`, `reason` |
| `actual` | | M6으로 실제값을 받기 전에는 `null`, 받은 뒤에는 M6 본문 그대로 `{level, summary}` (12/18 재원과 합의) |

### M6 실제값 · [예시](examples/M6-actual.json)

| 칸 | 형 | 뜻 |
| --- | --- | --- |
| `level` | 단계 | 사용자가 고른 단계 |
| `summary` | 요약 숫자 | Unreal에서 끝까지 돌린 뒤의 값. 예상치와 달리 `null`이 없고 늘 숫자다 |

### M7 추천 요청 · [예시](examples/M7-recommend-request.json), M8 추천 · [예시](examples/M8-recommend-response.json)

M7은 `events`와 끝난 단계들의 `level`, `summary`를 보낸다. M8은 `level`과 `reason`(한두 줄)을 돌려준다. 서버는 추천의 기준을 모르고, 받은 것을 그대로 보관하고 돌려준다.

## 6. 되풀이되는 덩어리

### 6.1 이벤트 (초안: 재원, 확인: 우린)

| 칸 | 형 | 필수 | 뜻 |
| --- | --- | --- | --- |
| `type` | 종류 | 예 | 아래 표 |
| `target` | 글자 | 종류에 따라 | 무엇에 일어났나 |
| `targets` | 글자 목록 | 종류에 따라 | 대상이 여럿일 때 |
| `amount` | 수 | 종류에 따라 | 얼마나 |
| `count`, `delay_s` | 수 | 종류에 따라 | 출고 지연의 대수와 늦어지는 초 |
| `start_s` | 수 | 예 | 언제부터 |
| `duration_s` | 수 | 아니오 | 얼마 동안. 끝까지 이어지면 `null`. 한 번에 끝나는 종류는 쓰지 않는다 |
| `known_s` | 수 | 아니오 | 언제 통보받았나. 비우면 `start_s`. 제안. Unreal은 아직 보내지 않는다 |

시연에 쓰는 세 종류 (2026-12-18 정함). 입력 범위는 [`backend.md`](../dashboard/backend.md)의 "이벤트 입력 범위".

| `type` | 대상 | 세기 | 예 |
| --- | --- | --- | --- |
| `ZONE_CLOSED` 야적장 사용 불가 | `target`: 구역 하나 (`A4`) | `amount`: 막는 열의 비율 0.25, 0.5, 0.75, 1 | A4 구역 전체, 6시간 |
| `AMR_FAULT` AMR 고장 | `targets`: AMR 1~3대 (`AMR-B17`) | 없음 | AMR-B17 외 2대, 3시간 |
| `DELIVERY_DELAY` 출고 지연 | `target`: 공장 `F1`~`F5`, `count`: 1~100대 | `delay_s`: 늦어지는 초 | F2 38대, 2시간 지연 |

- 시작 시각: Unreal 입력 창에서 지금, 1·2·3·6시간 뒤 가운데 고른다. `start_s = base_s + 고른 값`이고 기간은 `start_s`부터 센다. 그 전에는 예정이다(develop d454bde).
- 야적장 사용 불가: 막힌 칸에는 새로 세울 수 없고, 서 있던 차도 꺼내 싣지 못한다. 풀리는 시각 뒤에 다시 쓴다. 그래서 막힌 칸의 차를 미리 옮기는 재배치는 `start_s` 전에 끝나야 한다. 사용 불가가 시작되면 그 칸의 차를 꺼내지도 그 칸으로 옮기지도 못하고, 그때까지 못 옮긴 재배치는 건너뛰어 `blocked`에 든다.
- 출고 지연: `start_s` 뒤 그 공장에서 나오는 첫 `count`대만 `delay_s`만큼 늦게 나오고, 그 뒤 차는 계획대로 나온다.

나중에 볼 종류. 화면 입력이 아직 없다.

| `type` | `target` | `amount` | 비고 |
| --- | --- | --- | --- |
| `PRODUCTION_DELAY` 생산 지연 | 공장 `EV`, `F1`~`F5` | 평소 대비 생산량 비율, 0 이상 1 이하 | `backend/README.md`. 출고 지연이 이 일부를 대신한다 |
| `QUALITY_HOLD` 품질 보류 | `vin` 목록 또는 차종 | 없음 | `backend/README.md` |
| `SHIP_DELAY` 배 지연 | `S1`, `S2` | 늦어지는 초. 이르면 음수 | 운항 계획(`yard.ships`)이 생겨 이제 표현할 수 있다 |

예전 제안 `ROBOT_DOWN`(구역별 조 수)은 `AMR_FAULT`(AMR 번호 지정)로 바꿨다.

### 6.2 대기장 상태 (초안: 재원)

12/18 재원의 api.md(develop 8414304, 10ed66b)에서 확정한 모양이다.

| 칸 | 담는 것 | 비고 |
| --- | --- | --- |
| `plan_ref` | 어느 생산계획서로 돌렸는가 (`production_plan.csv`) | 계획서 전체를 보내지 않는다. 계산 서버는 저장소의 `backend/scorer/data/demo/production_plan.csv`를 쓴다(Unreal과 같은 파일) |
| `layout` | 칸 구조 판 `{"slots": 12150, "hash": "..."}` | 칸 구조 파일은 싣지 않고 계산 서버가 저장소의 `yard_slots.csv`, `yard_access.csv`를 쓴다. `hash`가 다르면 계산 서버는 400 `LAYOUT_MISMATCH`로 거절한다. 셈하는 법은 [`backend.md`](../dashboard/backend.md) |
| `next_seq` | 아직 공장을 나오지 않은 첫 차의 `seq` | 그 뒤의 계획은 계획서에서 읽는다 |
| `slots` | 빈칸이 아닌 칸만. `slot`, `state`, `vin` | `yard_slots.csv`의 칸 이름 |
| `vehicles` | 공장을 나왔고 아직 실리지 않은 차. `vin`, `seq`, `region`, `ship`, `plan_off_s`, `state` | `plan_off_s`는 생산계획서의 공장 출고 계획 시각. 없으면 실제로 나온 시각 |
| `robots` | 인계 구역별 조 수 | 기본 `B` 40, `C` 16, 합계 56조 (12/21 재원, develop 기준). 고장 난 조는 뺀 수. AMR별 배터리는 싣지 않는다 |
| `closed_slots` | `base_s`에 이미 사용 불가인 칸. `{"zone": "B5", "columns": [1, 56], "until_s": 43200}`처럼 구역, 이어진 열 범위(양 끝 포함), 풀리는 시각 | 끝까지 막혀 있으면 `until_s`가 `null`. 칸 하나하나를 적으면 구역 전체를 막을 때 2,000칸이 넘어서 묶었다 |
| `ships` | 운항 계획. `ship`, `load_start_s`(선적 시작), `departure_s`(출항), `capacity`(실을 수 있는 대수), `loaded`(이미 실린 대수) | `departure_s`까지 실리지 않은 그 배의 차가 있으면 지연이다. 시각은 아직 임시 |

### 6.3 칸 배정, 재배치, 로봇 배분 (초안: 연창)

**칸 배정** `assignments`: 아직 주차하지 않은 차를 어느 칸에 세울지. `parking_assignment.csv`와 같은 내용이다.

| 칸 | 뜻 |
| --- | --- |
| `vin` 또는 `seq` | 어느 차 |
| `slot` | 어느 칸 |

**재배치** `moves`: 이미 서 있는 차를 옮긴다. 제안.

| 칸 | 뜻 |
| --- | --- |
| `vin` | 어느 차 |
| `from_slot`, `to_slot` | 어디서 어디로 |
| `order` | 몇 번째로 옮기나 |

같은 칸이나 같은 차가 두 번 나오면 안 된다. 옮길 차의 앞(통로 쪽)을 다른 차가 막고 있으면 그 차도 함께 `moves`에 넣고, 먼저 옮길 차에 더 작은 `order`를 준다. 그래서 `summary.moved`는 고른 대수보다 클 수 있다(12/18 연창). 재배치가 지켜야 할 조건(같은 주차장 안에서만 옮기기, 안쪽부터 채우기, 앞 차를 먼저 옮기기, 사용 불가 칸 피하기)은 [`api.md`](../dashboard/api.md)와 [`backend.md`](../dashboard/backend.md)에 있다. 지키지 않은 항목은 Unreal이 건너뛰고 `blocked`에 더한다.

**로봇 배분** `robots`: 대응안이 정하는 구역별 로봇 조 수. 선택 (12/21 재원).

```json
"robots": {"B": {"park": 8, "relocate": 6}, "C": {"park": 8}}
```

| 칸 | 뜻 |
| --- | --- |
| `park` | 선적하는 동안 주차를 맡는 조 수 (빼면 Unreal 기본 규칙. 시연 데이터에서는 B 40조 중 15, C 16조 중 8) |
| `relocate` | 재배치 전용 조 수 (기본 0). `moves`만 옮기고, 그 구역의 `moves`가 끝나면 선적으로 돌아간다 |

나머지 조는 선적을 맡는다. `robots`가 없으면 Unreal 기본 규칙을 쓰고, 구역 하나를 빼면 그 구역만 기본 규칙을 쓴다. 범위(`park` 1 이상, `park + relocate` ≤ 조 수 − 1)와 그 밖의 규칙은 [`api.md`](../dashboard/api.md)의 "로봇 배분 jobs[].robots (선택)"에 있다(develop 02d54d2, 12/21 합쳐짐). 서버는 받은 그대로 저장하고 M5로 돌려준다.

### 6.4 요약 숫자 (초안: 우린)

재원의 시뮬레이션이 이미 세는 숫자를 쓴다.

| 이름 | 뜻 | 단위 |
| --- | --- | --- |
| `relocations` | 선적 때 앞을 막은 차를 옮겨 세운 횟수 | 회 |
| `out_of_order` | 차례를 어기고 실은 차 | 대 |
| `blocked` | 배정한 칸에 세울 수 없어 기본 규칙으로 넘긴 차 | 대 |
| `load_time_s` | `base_s`부터 마지막 대상 차가 배에 실린 시각까지 | 초 |
| `exit_wait_avg_s`, `exit_wait_max_s` | 공장 출구에서 기다린 시간 | 초 |
| `departures` | 출항 횟수 | 회 |
| `moved` | 대응안이 재배치한 차 | 대 |
| `ships` | 배마다 `ship`, `planned_s`, `expected_s`, `on_time`. 그 배에 실려야 할 차 가운데 못 실은 차가 있으면 `on_time`은 거짓이다(12/21 합의). 제안(재원) | |
| `amr_work_s` | 재배치에 로봇이 쓴 시간의 합. 제안(재원) | 초 |
| `amr_distance_m` | 모든 로봇이 `base_s`부터 움직인 거리의 합. 제안(재원) | m |
| `not_loaded` | 끝까지 사용 불가인 구역에 갇혀 이번 선적 대상에서 뺀 차. 계산 서버 예상치(M4)에만 있고 M6 실제값에는 넣지 않는다(12/21 우린 제안, 재원 동의). 제안 칸이라 서버는 검사하지 않고 그대로 저장한다 | 대 |

계산 서버의 예상치에서는 `exit_wait_avg_s`, `exit_wait_max_s`, `amr_distance_m` 셋만 `null`이 될 수 있다(간이 모형으로 맞히기 어려움). Unreal은 "-"로 보인다. 다른 칸은 늘 숫자이고, M6 실제값에는 `null`이 없다(12/18 우린 제안, 재원 확인, develop 10ed66b).

재는 방법은 [`backend.md`](../dashboard/backend.md)의 "요약 숫자를 재는 방법"을 따른다. 계산 서버의 예상치도 같은 정의로 낸다. 단축 시간은 `NONE`의 `load_time_s`에서 그 단계의 `load_time_s`를 뺀 값이다(Unreal이 계산한다).

## 7. 상태

| 단계(job)의 상태 | 뜻 |
| --- | --- |
| `QUEUED` | 기다림. 동시에 `JOB_MAX_CONCURRENCY`(기본 2)개까지 돈다 |
| `RUNNING` | 계산 중 |
| `DONE` | 끝남 |
| `FAILED` | 실패. `failure_reason`이 붙는다 |

| `failure_reason` | 뜻 |
| --- | --- |
| `TIMEOUT` | 제한 시간을 넘김 |
| `SCORER_UNREACHABLE` | 계산 서버에 닿지 못함 |
| `SCORER_ERROR` | 계산 서버가 오류로 답함 |
| `INTERRUPTED` | 계산 도중 서버가 재시작됨. 서버가 켜질 때 `RUNNING`으로 남은 것을 이것으로 바꾼다 |

요청(order)의 상태는 저장하지 않고 단계들에서 계산한다. 하나라도 `QUEUED`나 `RUNNING`이면 `RUNNING`, 모두 `DONE`이면 `DONE`이다. 일부만 실패했을 때 무엇이라 부를지와 그때도 추천할지는 정해지지 않았다.

다시 계산(`attempts`)하면 같은 단계에 시도 기록이 하나 더 쌓이고, 단계의 상태는 마지막 시도를 따른다.

## 8. 시간 예산

Unreal은 1초마다 조회하고, 30초 안에 네 단계가 끝나지 않으면 남은 카드를 실패로 보인다([`api.md`](../dashboard/api.md)). 서버는 계산 서버 호출을 그 안에 끝내야 한다.

| 값 | 지금 | 비고 |
| --- | --- | --- |
| Unreal 조회 제한 | 30초 | api.md |
| `SCORER_TIMEOUT_S` | **10초** (12/18 정함) | 보통 0.3~2초, 최대 6초(연창 측정, 노트북, 대응안 v3 기준)라 10초가 넘으면 고장으로 본다. 추천 호출도 이 값을 쓴다. 서버 기본값과 `.env.example` 모두 10초(TTN-31, TTN-37). 서버 기본값은 TTN-31(PR #20)이 합쳐지기 전이라 12/21 `develop`에는 아직 300초다 |
| `JOB_MAX_CONCURRENCY` | **2** (12/18 정함) | 2이면 네 단계가 두 번에 나뉘어 돈다 |

30초 안에 끝나려면 한 단계의 계산 시간이 이만큼 안이어야 한다(계산, 추천과 네트워크 시간은 뺐다).

| `JOB_MAX_CONCURRENCY` | 단계 계산이 이어지는 차례 | 한 단계 상한 |
| --- | --- | --- |
| 1 | 4 | 7.5초 |
| 2 | 2 | 15초 |
| 4 | 1 | 30초 |

계산 서버가 실제로 동시에 몇 개를 처리하는지(워커 수, 코어 수)에 따라 2나 4로 올려도 빨라지지 않을 수 있다. 잰 값: 가짜 계산 서버 한 단계 약 3초(도현, 70% 찬 야적장), 진짜 계산 서버 `/evaluate` 한 번 보통 0.3~2초, 최대 6초(연창, 노트북, 대응안 v3 PR #12). 최대 6초로 2개씩 돌면 네 단계가 약 12초 안에 끝나므로(계산) 30초 예산에 여유가 있다. 2개를 동시에 돌릴 때와 배포 서버에서 걸리는 시간은 확인 못 함.
