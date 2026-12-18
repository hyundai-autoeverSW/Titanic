# 화면

> 상태: 초안. [문서 목록](README.md)

## Unreal 대시보드

화면 설계는 재원의 [`docs/dashboard/README.md`](../dashboard/README.md)가 기준이다. 화면 그림 다섯 장(기본 재생, 이벤트 입력, 대응안 비교와 미리 보기, 결과 요약, 지도 확대)과 화면 항목별 필드는 거기와 [`api.md`](../dashboard/api.md)의 "화면 항목과 필드"에 있다.

## 기다릴 때와 실패할 때

정상일 때만 그리면 서버가 느리거나 멈췄을 때 화면이 그냥 멈춘다. 서버가 주는 것과 화면에 보일 것을 맞춰 둔다.

| 경우 | 서버가 주는 것 | 화면에 보일 것 |
| --- | --- | --- |
| 입력이 틀림 | 400, `code`, `field`, `message` | 그 입력 칸 옆에 `message`. 제안 |
| 서버가 바쁨 | 429, `QUEUE_FULL` | 잠시 뒤 다시 하라는 안내. 제안. dashboard 문서에 아직 없음 |
| 계산 중 | `QUEUED`, `RUNNING` | 진행 표시 |
| 계산 실패 | `FAILED`, `error.code`, `error.message` | `message`를 보이고 다시 요청하거나 취소 |
| 30초 안에 끝나지 않음 | 아직 `RUNNING` | Unreal이 실패로 표시 (backend.md) |
| 서버에 닿지 않음 | 응답 없음 | Unreal이 가짜 응답을 쓰고 `가짜 응답` 표시 (backend.md) |

## 결과 보고서 (S-07, 제안)

요청마다 생산계획 수정, 재배치 목록, 미대응·예측값·실제값 비교를 HTML 한 장과 CSV로 내려준다. 화면 담당은 정하는 중이다.
