# 정해지지 않은 것

> 상태: 초안. 정해지면 줄을 지우고 정한 내용을 해당 문서에 옮긴다. [문서 목록](README.md)

## 2026-12-18에 정해진 것

- Unreal과 서버는 HTTP로 잇는다. 주소와 칸 이름은 이 폴더의 [인터페이스 명세](02-interface.md)가 기준이고, Unreal 쪽 사용법은 `docs/dashboard/api.md`에 있다
- 시연 이벤트는 `ZONE_CLOSED`, `AMR_FAULT`, `DELIVERY_DELAY`. 배 지연은 나중에 본다
- 운항 계획은 `sim/sailing_plan.csv`로 Unreal이 읽는다
- 대시보드는 재원, 결과 보고서 화면과 가짜 계산 서버는 도현이 맡는다
- `yard.layout`, `closed_slots`, `ships`, `vehicles[].plan_off_s`는 재원의 api.md(develop 8414304) 모양으로 확정
- 예상치의 `exit_wait_avg_s`, `exit_wait_max_s`, `amr_distance_m`은 `null`을 허용한다. Unreal은 "-"로 보인다 (develop 10ed66b)
- 조회 응답(M5)에 `actual`. 429에는 `Retry-After`
- 계산 서버는 Python (연창, 우린)
- 재배치에서 앞 차가 막고 있으면 같이 옮기고 먼저 옮길 차에 작은 `order` (연창)
- 시간 예산: `SCORER_TIMEOUT_S` 10초, `JOB_MAX_CONCURRENCY` 2. 연창이 잰 `/evaluate` 한 번은 보통 0.3~0.4초, 최대 2.1초(대응안 v2, PR #12, 시연 데이터) (지우)

## 먼저 정할 것

- [ ] 무대응의 정의, 절약 시간이 무엇의 시간인지. Unreal 임시 값은 `load_time_s`의 차이 (우린, 모두)
- [ ] 요약 숫자의 `ships`, `amr_work_s`, `amr_distance_m`을 확정할지. 아직 제안이다 (지우, 우린, 연창)

- [ ] 폐쇄가 끝까지(`duration_s`가 `null`) 이어져 차가 갇히면 `load_time_s`가 약 10^12초로 나온다(연창 측정). `load_time_s`는 `null`이 안 되는 칸이라 어떻게 낼지 정해야 한다 (우린, 연창, 재원)
- [ ] 시연 데이터 불일치: `sailing_plan.csv`는 S1 출항 57,600·용량 10,800인데 `initial_yard.json`의 `ships`는 옛 값(158,400·1,452) (우린, 재원)

## 만들면서 정할 것

- [ ] 계산 한 번에 걸리는 시간 (연창, 우린)
- [ ] 추천의 기준 (연창, 우린, 모두)
- [ ] 일부 단계만 실패했을 때 요청의 상태와 추천 여부. Unreal은 실패한 카드만 따로 그린다 (지우, 연창)
- [ ] 대기장 상태 한 건의 크기(Unreal 추정 1~2 MB)와, 서버가 통째로 저장할지 (지우)
- [ ] 다른 주차장으로 옮기는 재배치를 허용할지. 지금은 허용하지 않음 (재원, 연창)

## 배포

- [ ] 재원의 컴퓨터에서 같은 와이파이로 픽셀 스트리밍이 되나 (재원, 지우)
- [ ] AWS GPU 한도 증설. 2026-12-17에 시드니 리전 4 vCPU를 신청해 대기 중. 서울 리전은 지금 플랜에서 쓸 수 없다 (지우)
