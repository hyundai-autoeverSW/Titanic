# Titanic

울산 수출 완성차 야적장에서 이벤트(야적장 사용 불가, AMR 고장, 출고 지연)가 났을 때, 차를 어떻게 옮길지 대응안을 계산해 추천하는 시스템이다. Unreal에서 재생하다가 이벤트를 넣으면 미대응과 대응안 세 단계의 예측값과 추천이 나오고, 고른 안대로 이어서 재생한다.

> 이 파일은 초안이다. 2026-12-17 회의 기준이며 팀이 합의한 규칙이 아니다.

## 저장소와 브랜치

- 저장소: https://github.com/hyundai-autoeverSW/Titanic
- 기준 브랜치는 `develop`이다. 작업 브랜치는 최신 `develop`에서 만들고, PR도 `develop`으로 연다.
- `develop`에서 확인된 것을 `main`으로 올린다.

## 작업을 시작하기 전에

1. `docs/specs/README.md`를 읽는다.
2. 자기 할 일은 Jira에서 확인한다.
3. 주고받는 형식을 건드리는 작업이면 그 경계의 기준 문서를 읽는다. Unreal ↔ 서버는 `docs/dashboard/api.md`와 `backend.md`, 서버 ↔ 계산 서버와 서버 안의 상태는 `docs/specs/02-interface.md`다.
4. 생산계획서, 운항 계획, 주차면, 차량 기록의 형식은 `docs/simulation.md`와 `docs/yard.md`가 기준이다.
5. 예시 JSON은 `docs/dashboard/examples/`(Unreal ↔ 서버)와 `docs/specs/examples/`(서버 ↔ 계산 서버)에 있다. 테스트와 가짜 응답에 그대로 쓴다.
6. 용어는 `docs/specs/01-overview.md`의 용어 표를 따른다.

## 폴더와 담당

| 폴더 | 내용 | 담당 |
| --- | --- | --- |
| `unreal/` | 시뮬레이션, 3D 재생, 대시보드 | 재원 |
| `backend/server/` | 요청 접수, 계산 요청, 기록, 조회 (Spring Boot, Java 21) | 지우 |
| `backend/scorer/` | 계산 서버: 대응안 알고리즘, 간이 모형 (아직 없음) | 우린, 연창 |
| `infra/` | Docker Compose, 모니터링 설정 | 지우 |
| `.github/workflows/` | CI | 지우 |
| `docs/specs/` | 서버, 계산 서버 쪽 설계 문서 | 모두. 모으는 사람은 지우 |
| `docs/dashboard/` | Unreal 화면, Unreal ↔ 서버 형식 | 재원 |
| `web/` | 12월 17일 회의에서 웹을 빼기로 했다. 폴더를 어떻게 할지는 정해지지 않았다 | |

자기 담당이 아닌 폴더는 고치지 않는다. 고쳐야 하면 담당자에게 먼저 말한다.

## 규칙

- 필드 이름, 주소, 상태 값은 기준 문서에 적힌 것을 쓴다. 문서에 없는 것이 필요하면 임의로 만들지 말고 문서에 제안으로 먼저 올린다.
- 양식을 바꿀 때는 문서를 먼저 고치고 접점의 상대에게 알린다. 누가 초안을 쓰고 누가 확인하는지는 `docs/specs/01-overview.md`에 있다.
- 문서에 "정해지지 않았다"고 적힌 것은 임의로 정하지 않는다. 사람에게 묻는다.
- 숫자는 측정한 것, 계산한 것, 가정한 것을 구분해 적는다. 확인하지 못한 것은 "확인 못 함"이라고 적는다.
- 비밀 값(`.env`, 키 파일, 토큰, 비밀번호)은 저장소와 대화에 넣지 않는다. 새 환경 변수는 `infra/.env.example`에 이름만 추가한다.
- Unreal과 계산 서버는 서로를 직접 부르지 않는다. 항상 서버를 거친다.

## 어디에 무엇을 적는가

| 도구 | 용도 |
| --- | --- |
| Jira (`raagnes.atlassian.net`, 스페이스 `TTN`) | 할 일. 기능 명세의 작업과 담당 |
| GitHub 이슈 | 트러블슈팅 기록. 막힌 문제와 푼 방법. 새 이슈의 "트러블슈팅 기록" 양식을 쓴다 |
| `docs/specs`, `docs/dashboard` | 설계 문서. 주고받는 양식의 기준 |
| Slack | 대화 |
| Notion | 회의록 |

문제를 풀었으면 같은 문제를 다음 사람이 다시 풀지 않도록 GitHub 이슈로 남긴다. 작업 전에 비슷한 증상이 이슈에 있는지 먼저 찾아본다.

Jira의 Bug와 GitHub 이슈는 나눠 쓴다.

- Jira의 Bug: 고쳐야 할 일. 담당자와 상태를 관리한다
- GitHub 이슈: 그 문제의 증상, 원인, 해결 과정. 코드와 커밋을 함께 남긴다
- 둘이 같은 문제를 다루면 서로의 링크를 적는다

## 띄우는 법

```
cd infra
cp .env.example .env    # 값을 채운다. GRAFANA_ADMIN_PASSWORD가 비어 있으면 띄우지 않는다
docker compose up -d --build
```

서버는 `http://localhost:${SERVER_PORT}`, 관리용 주소(`/actuator/health`, `/actuator/prometheus`)는 컨테이너 안의 6060 포트에서만 열린다. Prometheus는 `http://localhost:9090`, Grafana는 `http://localhost:3000`이다(내 컴퓨터에서만 열린다).
