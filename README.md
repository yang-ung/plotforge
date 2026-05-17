# PlotForge

PlotForge는 장편 소설 집필을 위한 온톨로지 기반 작업실입니다. 인물, 세력, 장소, 관계, 지식, 사건, 장면, 회차 원고를 한 워크스페이스에서 관리하고, 시점 지식 누수와 시간축 충돌을 빠르게 확인할 수 있게 설계되어 있습니다.

## 핵심 기능

- 한국어 우선 UI: 작품 선택, 설정/관계, 집필 작업실, AI 집필, 변화 분석 탭 제공
- 원고 중심 IDE 레이아웃: 좌측 화별 원고 탐색기, 중앙 원고 편집기, 우측 작가 보조 패널
- 선택 원고 컨텍스트 바: 현재 작품, 열린 원고, 전체/선택 화의 검토 대기 후보 수를 상단과 하단 상태 바에 고정 표시
- AI 설정 루프: 우측 보조 패널에서 `원고 → 설정 추출 → 후보 검토 → 설정 기반 집필` 흐름을 선택 화 기준으로 바로 실행
- 설정 관계 맵: 설정 운영 콘솔, 설정 인덱스, 검색/필터, 관계 돋보기, 인물·세력·장소·관계·지식·사건·장면 흐름 표시
- 회차 원고 관리: 원고 저장, 버전 기록, 현재 화 이어쓰기, AI 수정, 설정 변화 감지, 모순 검사
- 온톨로지 검증: 사망 인물 등장, 시점 인물이 모르는 사실 공개 같은 연속성 문제 탐지
- 온톨로지 후보 워크플로우: AI 또는 원고 분석이 만든 후보를 즉시 반영하지 않고 승인/반려 단계로 분리
- Codex 연동: Hermes의 ChatGPT Codex OAuth 세션을 사용해 설정 설계, 장면 워크플로우, 시장 조사 기반 집필 시퀀스를 실행
- 배포 경로: Docker Compose와 OCI 서버의 Nginx Proxy Manager 수동 include 구성을 지원

## 문서 맵

- [아키텍처](docs/architecture.md): FastAPI 앱, 도메인 모델, 워크스페이스 저장소, AI 연동, 프론트엔드 구조
- [API](docs/api.md): 엔드포인트, 요청 모델, 주요 응답, 오류 규칙
- [개발 가이드](docs/development.md): 로컬 설치, 테스트, 문서 유지 기준, 브랜치/커밋 절차
- [운영 가이드](docs/operations.md): Docker, OCI 배포, 환경 변수, 데이터 보존, 장애 점검
- [기획 문서](docs/plans/): MVP, 다중 에이전트 장면 워크플로우, 장편 집필 로드맵

## 로컬 실행

Python 3.11 이상이 필요합니다.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/uvicorn plotforge.app:app --reload
```

브라우저에서 `http://127.0.0.1:8000`을 엽니다.

## 테스트

```bash
.venv/bin/python -m pytest -q
```

테스트는 FastAPI 엔드포인트, 온톨로지 검증, 워크스페이스 저장소, Codex 연동 어댑터, 한국어 UI 문구와 레이아웃 계약을 함께 확인합니다.

## Docker 실행

```bash
docker compose up --build
```

기본 호스트 바인딩은 `127.0.0.1:8781`입니다. 포트를 바꾸려면 `PORT`를 지정합니다.

```bash
PORT=8790 docker compose up --build
```

## OCI 배포

```bash
chmod +x scripts/deploy_oci.sh
TARGET_DIR=/opt/plotforge PORT=8781 ./scripts/deploy_oci.sh
```

이 배포는 Docker 외부 네트워크 `proxy`가 이미 존재하고, Nginx Proxy Manager 컨테이너가 같은 네트워크에서 `plotforge:8000`으로 접근할 수 있다는 전제를 둡니다.

수동 프록시 include를 등록하려면 OCI 서버에서 다음 명령을 실행합니다.

```bash
sudo python3 scripts/register_npm_proxy.py
sudo docker restart npm-app-1
```

기본 도메인은 `pf.rsquared.kr`이며, HTTP 프록시가 `plotforge:8000`으로 전달됩니다. SSL은 DNS가 정상 연결된 뒤 Nginx Proxy Manager UI에서 추가합니다.

## 주요 환경 변수

| 변수 | 용도 | 기본값 |
| --- | --- | --- |
| `PLOTFORGE_WORKSPACE_JSON` | 단일 JSON 워크스페이스 파일을 강제로 로드합니다. 설정하면 내장 레지스트리 대신 해당 파일을 사용합니다. | `plotforge/data/demo_workspace.json` 또는 내장 데모 |
| `PLOTFORGE_CUSTOM_WORKSPACES_PATH` | 생성한 워크스페이스, 원고 수정본, 후보 승인 상태, 단서 상태를 저장할 JSON 파일 경로입니다. | `/app/data/custom_workspaces.json` 부모 디렉터리가 있을 때 |
| `PLOTFORGE_HERMES_AUTH_PATH` | Hermes Codex OAuth 인증 JSON 경로입니다. | `~/.hermes/auth.json` |
| `HERMES_REPO_PATH` | `hermes_cli` 모듈을 찾을 Hermes 저장소 경로입니다. | `~/.hermes/hermes-agent` |
| `PLOTFORGE_CODEX_MODEL` | 일반 생성의 기본 Codex 모델입니다. | 사용 가능한 첫 번째 모델 |
| `PLOTFORGE_CODEX_WORKFLOW_MODEL` | 워크플로우형 생성의 우선 모델입니다. | `gpt-5.4-mini`, `gpt-5.4`, `gpt-5.5` 순으로 선택 |
| `PORT` | Docker Compose 호스트 바인딩 포트입니다. | `8781` |
| `TARGET_DIR` | OCI 배포 스크립트의 배포 대상 디렉터리입니다. | `/opt/plotforge` |

## 저장 구조

기본 실행에서는 `royal-mystery`, `star-archive` 내장 워크스페이스를 사용합니다. 사용자가 만든 워크스페이스와 원고 수정은 `PLOTFORGE_CUSTOM_WORKSPACES_PATH` 또는 컨테이너의 `/app/data/custom_workspaces.json`에 저장됩니다.

단일 워크스페이스 JSON을 검증하거나 재현해야 할 때는 `PLOTFORGE_WORKSPACE_JSON`을 지정합니다.

```bash
PLOTFORGE_WORKSPACE_JSON=/absolute/path/workspace.json .venv/bin/uvicorn plotforge.app:app --reload
```

## 저장소 구조

```text
plotforge/
  app.py                 FastAPI 앱 팩토리와 HTTP 라우트
  ontology.py            Pydantic 기반 스토리 온톨로지 모델과 장면 검증
  workspaces.py          워크스페이스 레지스트리, 원고 저장, 후보/단서 상태 관리
  codex.py               Hermes Codex 인증, 모델 선택, AI 워크플로우 어댑터
  templates/index.html   한국어 집필 IDE 화면
  static/app.js          브라우저 상태 관리와 API 호출
  static/styles.css      반응형 IDE 레이아웃과 컴포넌트 스타일
tests/                   엔드포인트, 도메인, UI 계약 테스트
scripts/                 OCI 배포와 Nginx Proxy Manager include 등록 스크립트
docs/                    아키텍처, API, 개발, 운영 문서
```

## 빠른 점검

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest -q
.venv/bin/uvicorn plotforge.app:app --reload
```

서비스 상태는 다음 엔드포인트로 확인합니다.

```bash
curl http://127.0.0.1:8000/api/health
```

정상 응답은 현재 로드된 워크스페이스 이름을 포함합니다.
