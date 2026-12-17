# API 명세

> 상태: 초안. 2026-12-17 회의 기준이며 팀이 합의한 문서가 아니다. 제안으로 채운 부분은 본문에 표시했다. [문서 목록](README.md)

주소는 서버에 다섯 개, 계산 서버에 세 개다. 모두 제안이며, 주소 이름은 서버 설계에서 쓰던 말(order는 비교 요청, job은 단계 하나의 계산으로 무대응도 job이다, attempt는 계산을 한 번 시도한 기록)을 따랐다.

## 서버 (Unreal이 부른다)

| 방식 | 주소 | 하는 일 | 보내는 것 | 돌아오는 것 |
| --- | --- | --- | --- | --- |
| POST | /api/orders | 비교 요청 접수 | M1. 머리말에 Idempotency-Key | 202와 M2 |
| GET | /api/orders/{orderId} | 진행 상태와 결과 조회 | 없음 | 200과 M5 |
| POST | /api/orders/{orderId}/jobs/{jobId}/attempts | 실패한 대응안을 다시 계산 | 없음 | 202 |
| POST | /api/orders/{orderId}/selection | 고른 대응안 기록 | 고른 jobId | 200 |
| POST | /api/orders/{orderId}/actual | 끝난 뒤 실제값 기록 | M6의 실제 요약 숫자 | 200 |

공통 규칙은 다음과 같다.

- 요청과 응답은 JSON이다
- 시각은 시뮬레이션 시작부터 흐른 시간(시간 단위 소수)으로 적는다
- 번호(orderId, jobId)는 추측할 수 없는 값(UUID)이다
- 같은 Idempotency-Key로 같은 내용이 다시 오면 처음의 응답을 그대로 돌려준다
- 오류 응답은 어느 칸이 왜 틀렸는지를 담는다

## 계산 서버 (서버가 부른다)

| 방식 | 주소 | 하는 일 | 보내는 것 | 돌아오는 것 |
| --- | --- | --- | --- | --- |
| POST | /evaluate | 단계 하나를 계산. 비교 요청 한 건에 네 번 부른다 | M3 | 200과 M4 |
| POST | /recommend | 네 결과 가운데 하나를 추천 | M7 | 200과 M8 |
| GET | /health | 살아 있는지 확인 | 없음 | 200 |

| 계산 서버의 응답 | 뜻 | 서버가 하는 일 |
| --- | --- | --- |
| 200 | 계산 완료 | 결과 저장, DONE |
| 400 | 받은 값이 잘못됨 | FAILED, SCORER\_ERROR |
| 503 | 지금 바빠서 못 받음 | 잠시 뒤 다시 시도 |
| 504 또는 응답 없음 | 제한 시간 안에 못 끝냄 | FAILED, TIMEOUT |
| 연결 안 됨 | 계산 서버가 떠 있지 않음 | FAILED, SCORER\_UNREACHABLE |

Unreal은 계산 서버를 직접 부르지 않는다. 계산 서버의 주소는 바깥에 열지 않는다.

## 조회 응답의 예

모양을 보여 주기 위한 예이고, 칸 이름은 확정이 아니다. 숫자 자리는 비워 두었다.

```json
{
  "orderId": "...",
  "status": "DONE",
  "baseHour": 32.5,
  "recommendation": { "jobId": "...", "reason": "..." },
  "jobs": [
    { "jobId": "...", "level": "NONE", "status": "DONE", "summary": {}, "moves": [] },
    { "jobId": "...", "level": "SMALL", "status": "DONE", "summary": {}, "moves": [] },
    { "jobId": "...", "level": "MEDIUM", "status": "DONE", "summary": {}, "moves": [] },
    { "jobId": "...", "level": "LARGE", "status": "FAILED", "failureReason": "TIMEOUT" }
  ]
}
```

비교 요청(order)의 상태는 저장하지 않고 네 계산(job)의 상태에서 계산한다. 하나라도 계산 중이면 RUNNING, 모두 끝났으면 DONE이며, 일부만 실패한 경우를 어떻게 부를지는 정해지지 않았다.

추천은 네 계산이 끝난 뒤 계산 서버에 따로 묻는다. 서버는 추천의 기준을 모르고, 받은 추천과 이유를 그대로 보관하고 돌려준다. 일부 계산이 실패했을 때 남은 것만으로 추천할지는 정해지지 않았다.
