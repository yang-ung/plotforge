# PlotForge 개발 가이드

## 요구 사항

- Python 3.11 이상
- Git
- Docker와 Docker Compose 플러그인
- Codex AI 기능을 검증하려면 Hermes 인증 파일 또는 테스트용 `codex_service` 스텁

## 초기 설정

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

설치 확인:

```bash
.venv/bin/python -m pytest -q
```

로컬 서버 실행:

```bash
.venv/bin/uvicorn plotforge.app:app --reload
```

브라우저 주소:

```text
http://127.0.0.1:8000
```

## 자주 쓰는 개발 명령

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest tests/test_app.py -q
.venv/bin/python -m pytest tests/test_workspaces.py -q
.venv/bin/python -m pytest tests/test_codex.py -q
.venv/bin/uvicorn plotforge.app:app --reload --port 8000
docker compose up --build
```

## 코드 구조 기준

| 경로 | 책임 |
| --- | --- |
| `plotforge/app.py` | FastAPI 앱 팩토리, 라우트, 서비스 주입 |
| `plotforge/ontology.py` | Pydantic 도메인 모델과 장면 검증 |
| `plotforge/workspaces.py` | 내장 워크스페이스, 저장 파일, 원고/후보/단서 상태 |
| `plotforge/codex.py` | Hermes Codex 인증과 AI 워크플로우 |
| `plotforge/templates/index.html` | 한국어 단일 페이지 UI 마크업 |
| `plotforge/static/app.js` | 브라우저 상태, 렌더링, API 호출 |
| `plotforge/static/styles.css` | IDE 레이아웃과 반응형 스타일 |
| `tests/` | API, 도메인, UI 계약 테스트 |
| `docs/` | 아키텍처, API, 개발, 운영 문서 |

## 앱 팩토리 사용

테스트와 확장을 위해 `create_app()`을 우선 사용합니다.

```python
from fastapi.testclient import TestClient

from plotforge.app import create_app

client = TestClient(create_app())
response = client.get("/api/health")
assert response.status_code == 200
```

Codex 네트워크 호출을 피해야 하는 테스트는 `codex_service`를 주입합니다.

```python
from plotforge.app import create_app
from plotforge.codex import CodexStatus


class FakeCodexService:
    def status(self) -> CodexStatus:
        return CodexStatus(
            connected=True,
            provider="openai-codex",
            source="test",
            base_url="https://chatgpt.com/backend-api/codex",
            default_model="fake-model",
            available_models=["fake-model"],
            auth_mode="chatgpt",
        )


app = create_app(codex_service=FakeCodexService())
```

라우트가 `model_dump()`를 호출하므로 스텁도 실제 서비스처럼 Pydantic 모델을 반환해야 합니다.

## 테스트 전략

현재 테스트는 기능별 계약을 강하게 잡고 있습니다.

- `tests/test_app.py`: 루트 HTML, health, 레거시 workspace/scene endpoint, JSON 파일 로딩
- `tests/test_ontology.py`: 시간축, 관계, 지식, 장면 검증
- `tests/test_codex.py`: Codex status, JSON 추출, 생성 워크플로우, 스텁 서비스
- `tests/test_workspaces.py`: 다중 워크스페이스, 원고 저장, 후보 승인, 설정 단서, 한국어 UI 계약, 반응형 레이아웃

변경 범위별 최소 검증:

| 변경 범위 | 최소 명령 |
| --- | --- |
| 온톨로지 모델 | `.venv/bin/python -m pytest tests/test_ontology.py -q` |
| API 라우트 | `.venv/bin/python -m pytest tests/test_app.py tests/test_workspaces.py -q` |
| Codex 연동 | `.venv/bin/python -m pytest tests/test_codex.py -q` |
| UI 문구와 레이아웃 | `.venv/bin/python -m pytest tests/test_workspaces.py -q` |
| 배포 파일 | `docker compose config`와 `.venv/bin/python -m pytest -q` |
| 문서만 변경 | `.venv/bin/python -m pytest -q` |

문서만 변경해도 공개 명령, 환경 변수, API 경로가 실제 코드와 어긋나지 않는지 전체 테스트를 실행합니다.

## 로컬 데이터 격리

개발 중 사용자 생성 워크스페이스를 저장하려면 별도 파일을 지정합니다.

```bash
PLOTFORGE_CUSTOM_WORKSPACES_PATH=/tmp/plotforge-custom-workspaces.json .venv/bin/uvicorn plotforge.app:app --reload
```

단일 JSON 워크스페이스 재현:

```bash
PLOTFORGE_WORKSPACE_JSON=/absolute/path/workspace.json .venv/bin/uvicorn plotforge.app:app --reload
```

테스트에서는 `tmp_path`와 `monkeypatch.setenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", str(tmp_path / "custom_workspaces.json"))`를 사용해 저장 파일을 격리합니다.

## AI 연동 개발

Codex 경로는 Hermes 인증을 전제로 합니다.

```bash
PLOTFORGE_HERMES_AUTH_PATH=/Users/yangd/.hermes/auth.json \
HERMES_REPO_PATH=/Users/yangd/.hermes/hermes-agent \
.venv/bin/uvicorn plotforge.app:app --reload
```

모델 고정:

```bash
PLOTFORGE_CODEX_MODEL=gpt-5.4-mini .venv/bin/uvicorn plotforge.app:app --reload
```

워크플로우형 모델만 따로 고정:

```bash
PLOTFORGE_CODEX_WORKFLOW_MODEL=gpt-5.4-mini .venv/bin/uvicorn plotforge.app:app --reload
```

AI 기능의 단위 테스트는 외부 네트워크에 의존하지 않습니다. 새 워크플로우를 추가할 때는 `CodexService` 프로토콜, 요청/응답 Pydantic 모델, `PlotForgeCodexService` 구현, FastAPI 라우트, UI 호출, 스텁 테스트를 함께 추가합니다.

## 프론트엔드 변경 기준

- 공개 UI 문구는 한국어 우선으로 유지합니다.
- 장편 집필 도구는 중앙 원고 편집 공간을 최우선으로 둡니다.
- 선택 원고의 상단 컨텍스트 바와 우측 AI 설정 루프는 집필 흐름의 핵심 내비게이션이므로, 원고 선택·후보 승인·설정 추출 이후 상태가 즉시 갱신되어야 합니다.
- 설정/관계 탭의 검색, 필터, 선택 화 맥락, 설정 인덱스는 `workspacePayload`만으로 계산되어야 하며, 새 API 의존성을 만들기 전에 기존 payload에서 충분히 표현 가능한지 먼저 확인합니다.
- 반복 작업은 좌측 탐색기, 중앙 편집기, 우측 보조 패널 사이에서 이동 거리를 줄이는 방향으로 배치합니다.
- 긴 AI 결과와 후보 목록은 내부 스크롤로 제한합니다.
- 모바일 레이아웃은 `viewport`, sticky quick nav, touch-safe 높이를 유지해야 합니다.
- UI 계약 문구를 바꾸면 `tests/test_workspaces.py`의 문자열 테스트를 함께 갱신합니다.

## 문서 변경 기준

코드 변경 시 관련 문서를 함께 갱신합니다.

| 코드 변경 | 갱신 문서 |
| --- | --- |
| API 추가/변경 | `docs/api.md` |
| 도메인 모델 또는 저장 구조 변경 | `docs/architecture.md` |
| 실행, 테스트, 환경 변수 변경 | `README.md`, `docs/development.md` |
| Docker, OCI, 프록시 변경 | `docs/operations.md` |
| 사용자 흐름 또는 제품 방향 변경 | `docs/plans/` 또는 README 기능 설명 |

문서 예시는 실제 실행 가능한 명령과 현재 코드에 존재하는 경로만 사용합니다. 존재하지 않는 환경 변수, 임시 함수명, 가상의 API 경로를 넣지 않습니다.

## 브랜치와 커밋 절차

기본 브랜치나 detached HEAD에서 작업할 때는 명명된 브랜치로 이동합니다.

```bash
git fetch --prune origin
git switch -c codex/descriptive-change-name
```

변경 확인:

```bash
git status --short
git diff --stat
git diff -- README.md docs/architecture.md docs/api.md docs/development.md docs/operations.md
```

검증:

```bash
.venv/bin/python -m pytest -q
```

스테이징은 의도한 파일만 지정합니다.

```bash
git add README.md docs/architecture.md docs/api.md docs/development.md docs/operations.md
```

커밋:

```bash
git commit -m "docs: refresh project documentation"
```

푸시:

```bash
git push -u origin codex/descriptive-change-name
```

## 릴리스 전 체크리스트

- `git status --short`가 의도한 변경만 보여야 합니다.
- `.venv/bin/python -m pytest -q`가 통과해야 합니다.
- README의 빠른 실행 명령이 실제로 동작해야 합니다.
- API 문서의 엔드포인트가 `plotforge/app.py`와 일치해야 합니다.
- 운영 문서의 볼륨, 포트, 프록시 대상이 `docker-compose.yml`과 일치해야 합니다.
- Codex 관련 환경 변수 이름이 `plotforge/codex.py`와 일치해야 합니다.
