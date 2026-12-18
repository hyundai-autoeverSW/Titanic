# 인터페이스 명세

> 상태: 초안. 팀이 합의한 문서가 아니다. "제안"이라고 적힌 칸은 담당자 확인 전이다. [문서 목록](README.md)

세 곳(Unreal, 서버, 계산 서버)이 서로를 기다리지 않고 따로 만들 수 있게 하는 계약이다. 경계마다 기준 문서가 하나씩 있다.

| 경계 | 기준 문서 | 주인 |
| --- | --- | --- |
| Unreal ↔ 서버 | 재원의 [`docs/dashboard/api.md`](../dashboard/api.md), [`backend.md`](../dashboard/backend.md), [예시](../dashboard/examples/) | 재원, 지우 |
| 서버 ↔ 계산 서버 | 이 문서 3절 | 지우, 연창, 우린 |
| 서버 안의 상태와 오류 | 이 문서 4~6절 | 지우 |
| 생산계획서, 운항 계획, 주차면, 차량 기록 | 재원의 [`docs/simulation.md`](../simulation.md), [`docs/yard.md`](../yard.md) | 재원 |

이름, 단위, 값(이벤트 종류, 단계 번호, 지역 코드, 지표 이름)은 모두 `docs/dashboard/api.md`를 따른다. 이 문서는 그 이름을 그대로 쓰고 새로 만들지 않는다. 둘이 다르면 그쪽이 맞다.

> `docs/dashboard`는 아직 `feat/dashboard-hud` 브랜치에만 있다. develop에 합쳐지기 전에는 위 링크가 develop에서 열리지 않는다.

## 1. 흐름

```mermaid
sequenceDiagram
  participant U as Unreal
  participant S as 서버
  participant C as 계산 서버
  U->>S: POST /api/comparisons (상태, 이벤트)
  S-->>U: 202 comparison_id, QUEUED
  loop 단계마다 0 미대응, 1, 2, 3
    S->>C: POST /evaluate
    C-->>S: 단계 결과 (지표, 재배치 목록)
  end
  S->>C: POST /recommend
  C-->>S: 추천 단계와 이유
  loop 1초마다
    U->>S: GET /api/comparisons/{id}
    S-->>U: QUEUED, RUNNING, DONE 또는 FAILED
  end
  U->>S: POST /api/comparisons/{id}/selection
  Note over U: 고른 단계의 재배치 목록대로 이어서 재생
  U->>S: POST /api/comparisons/{id}/actuals
```

Unreal은 계산 서버를 직접 부르지 않는다. 계산 서버의 주소는 바깥에 열지 않는다.

## 2. Unreal ↔ 서버: 서버가 지킬 것

주소, 본문, 예시는 [`api.md`](../dashboard/api.md)와 [`backend.md`](../dashboard/backend.md)를 그대로 따른다. 여기에는 서버 쪽에서 정해야 하는 것만 모은다.

| 항목 | 서버가 하는 일 | 근거 |
| --- | --- | --- |
| 접수 | `POST /api/comparisons`는 1초 안에 `202 {"comparison_id", "status": "QUEUED"}`. 계산은 뒤에서 | api.md |
| 조회 | `GET /api/comparisons/{id}`. `DONE`일 때만 `baseline`, `options`, `recommendation` | api.md |
| 선택, 실제값 | `selection`, `actuals`는 저장하고 `204`. `actuals`를 다시 받으면 나중 것으로 덮어씀 | backend.md |
| 본문 크기 | 요청이 1~2 MB(Unreal 쪽 추정)라 요청 크기 제한을 4 MB 이상으로 | backend.md |
| 요청 번호 | `R-` + 네 자리 (`R-0147`). 화면에 그대로 보인다 | backend.md. 서버가 정한다고 적힘 |
| 같은 요청 재전송 | 새 번호로 새로 계산한다. `Idempotency-Key` 머리말이 오면 같은 키는 처음 번호를 돌려준다. Unreal은 보내지 않아도 된다 | backend.md + 제안 |
| `saved_s` | 서버가 계산한다. 미대응의 `load_complete_s` − 그 단계의 `load_complete_s` | backend.md의 정의 |
| 대기열이 참 | `429`, `QUEUE_FULL` | 제안. **api.md에 없음. 재원에게 알릴 것** |
| 오류 본문 | `{"code", "message", "field"}`. `message`는 화면에 그대로 나오는 한국어 한 문장 | api.md |

Unreal은 조회를 30초 기다리고 실패로 표시한다. 서버의 계산 제한 시간은 이 안에 들어와야 한다(6절).

## 3. 서버 ↔ 계산 서버

### 3.1 주소

| 방식 | 주소 | 하는 일 | 보내는 것 | 돌아오는 것 |
| --- | --- | --- | --- | --- |
| POST | `/evaluate` | 단계 하나를 계산. 비교 요청 한 건에 네 번(0~3) 부른다 | [S1](examples/S1-evaluate-request.json) | 200, [S2](examples/S2-evaluate-response.json) |
| POST | `/recommend` | 네 결과 가운데 하나를 권한다 | [S3](examples/S3-recommend-request.json) | 200, [S4](examples/S4-recommend-response.json) |
| GET | `/health` | 살아 있는지 | 없음 | 200 |

`SCORER_TOKEN`이 설정돼 있으면 서버는 `X-Scorer-Token` 머리말을 붙이고, 계산 서버는 맞지 않으면 401로 답한다.

### 3.2 단계 계산 요청 `POST /evaluate` · [S1](examples/S1-evaluate-request.json)

Unreal이 보낸 본문에 계산할 단계 하나를 더해 그대로 넘긴다.

| 칸 | 형 | 뜻 |
| --- | --- | --- |
| `comparison_id` | 글자 | 요청 번호. 기록용 |
| `level` | 수 | `0` 미대응, `1`, `2`, `3` |
| `scenario_id`, `base_time_s`, `event`, `yard_state` | | Unreal이 보낸 값 그대로. 뜻은 api.md의 "데이터 항목" |

### 3.3 단계 계산 결과 · [S2](examples/S2-evaluate-response.json)

| 칸 | 형 | 뜻 |
| --- | --- | --- |
| `level` | 수 | 요청과 같은 값 |
| `name` | 글자 | 카드 제목. 예: `최소 이동`, `부분 재배치`, `전면 재배치`. 미대응은 `미대응` |
| `summary` | 글자 | 카드 설명 한 줄 |
| `metrics` | 덩어리 | api.md의 `metrics`에서 `saved_s`를 뺀 것. 뜻과 재는 법은 backend.md의 "지표 계산 기준" |
| `moves` | 목록 | api.md의 재배치 목록(`order`, `vin`, `from`, `to`). 미대응은 빈 목록 |
| `model_version` | 글자 | 계산 서버의 버전. 예측과 실제를 비교할 때 쓴다. 제안 |
| `elapsed_ms` | 수 | 계산에 걸린 시간 |

`moves`는 api.md와 backend.md의 "재배치 목록의 조건"을 지켜야 한다. 지키지 않은 항목은 Unreal이 건너뛰므로 예측과 실제가 어긋난다.

### 3.4 추천 `POST /recommend` · [S3](examples/S3-recommend-request.json), [S4](examples/S4-recommend-response.json)

보내는 것: `comparison_id`, `event`, `baseline`(0단계의 `metrics`), `options`(1~3단계의 `level`, `name`, `metrics`, `moved_count`).
돌아오는 것: `level`과 `reason`(한국어 한두 문장, 화면에 그대로 나온다).

서버는 추천의 기준을 모른다. 받은 것을 그대로 보관하고 Unreal에 돌려준다.

### 3.5 계산 서버의 답에 따라 서버가 하는 일

| 계산 서버의 답 | 서버가 하는 일 |
| --- | --- |
| 200 | 결과 저장. 그 단계는 `DONE` |
| 400, 401, 500 | 그 단계는 `FAILED`, `SCORER_ERROR` |
| 503 (바쁨) | 잠시 뒤 다시 보낸다. 횟수 상한은 정해지지 않았다 |
| `SCORER_TIMEOUT_S` 안에 답 없음 | `FAILED`, `TIMEOUT` |
| 연결 안 됨 | `FAILED`, `SCORER_UNREACHABLE` |

## 4. 서버 안의 상태

비교 요청 하나(comparison)에 단계(job) 넷(0~3)과 추천 하나가 붙는다. 단계마다 시도(attempt) 기록이 쌓이고, 단계의 상태는 마지막 시도를 따른다.

| 단계의 상태 | 뜻 |
| --- | --- |
| `QUEUED` | 기다림. 동시에 `JOB_MAX_CONCURRENCY`개까지 돈다 |
| `RUNNING` | 계산 중 |
| `DONE` | 끝남 |
| `FAILED` | 실패. `failure_reason`이 붙는다 |

| `failure_reason` | 뜻 |
| --- | --- |
| `TIMEOUT` | 제한 시간을 넘김 |
| `SCORER_UNREACHABLE` | 계산 서버에 닿지 못함 |
| `SCORER_ERROR` | 계산 서버가 오류로 답함 |
| `INTERRUPTED` | 계산 도중 서버가 재시작됨. 서버가 켜질 때 `RUNNING`으로 남은 것을 이것으로 바꾼다 |

비교 요청의 상태는 저장하지 않고 단계들에서 계산해 Unreal에 준다.

| Unreal에 주는 `status` | 조건 |
| --- | --- |
| `QUEUED` | 모든 단계가 `QUEUED` |
| `RUNNING` | 하나라도 `RUNNING`이거나, 단계는 끝났고 추천을 기다림 |
| `DONE` | 네 단계와 추천이 모두 끝남 |
| `FAILED` | 한 단계라도 `FAILED`. `error.code`는 그 `failure_reason`. 제안 |

일부 단계만 실패했을 때 나머지를 보여 줄지는 정해지지 않았다. 지금은 Unreal 화면이 전부 아니면 실패만 받으므로 위처럼 둔다.

## 5. 오류 코드

| `code` | HTTP | 언제 |
| --- | --- | --- |
| `INVALID_EVENT` | 400 | 이벤트 값이 범위를 벗어남. 범위는 backend.md의 "이벤트 입력 범위" |
| `INVALID_FIELD` | 400 | 그 밖의 칸이 틀림. `field`에 어느 칸인지 |
| `MISSING_FIELD` | 400 | 꼭 있어야 할 칸이 없음 |
| `NOT_FOUND` | 404 | 그런 요청 번호가 없음 |
| `QUEUE_FULL` | 429 | 기다리는 작업이 `JOB_QUEUE_MAX`를 넘음 |
| `TIMEOUT`, `SCORER_UNREACHABLE`, `SCORER_ERROR`, `INTERRUPTED` | 조회의 `error.code` | 4절의 `failure_reason` |

`INVALID_EVENT`는 api.md의 예시에 있는 이름이다. 나머지는 제안이다.

## 6. 시간 예산

Unreal은 접수 뒤 30초 안에 `DONE`을 받지 못하면 실패로 표시한다. 서버는 `/evaluate` 네 번과 `/recommend` 한 번을 그 안에 끝내야 한다.

| 값 | 지금 | 비고 |
| --- | --- | --- |
| Unreal 조회 제한 | 30초 | backend.md |
| `SCORER_TIMEOUT_S` | `.env.example`의 기본 300초 | **30초와 맞지 않는다.** 줄여야 한다 |
| `JOB_MAX_CONCURRENCY` | 2 | 2이면 `/evaluate`가 두 번에 나뉘어 돈다 |

계산 한 번의 시간을 재기 전까지의 가정: 동시에 2개씩 돌면 `/evaluate` 두 차례와 `/recommend` 한 번, 세 차례가 이어진다. 한 차례에 9초를 넘기면 30초를 넘는다(계산). 계산 시간을 잰 뒤 `SCORER_TIMEOUT_S`, `JOB_MAX_CONCURRENCY`, Unreal의 30초 가운데 무엇을 바꿀지 정한다.
