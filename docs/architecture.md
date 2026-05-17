# PlotForge 아키텍처

이 문서는 현재 코드 기준의 실행 구조와 데이터 흐름을 설명합니다.

## 시스템 개요

```mermaid
flowchart LR
  Browser["브라우저 UI<br/>templates/index.html<br/>static/app.js<br/>static/styles.css"]
  API["FastAPI<br/>plotforge/app.py"]
  Workspace["워크스페이스 저장소<br/>plotforge/workspaces.py"]
  Ontology["온톨로지 모델<br/>plotforge/ontology.py"]
  Codex["Codex 어댑터<br/>plotforge/codex.py"]
  Store["custom_workspaces.json"]
  Hermes["Hermes auth.json<br/>hermes_cli"]

  Browser --> API
  API --> Workspace
  API --> Ontology
  API --> Codex
  Workspace --> Ontology
  Workspace --> Store
  Codex --> Hermes
```

PlotForge는 서버 렌더링 HTML 한 장과 브라우저 JavaScript로 동작하는 경량 FastAPI 앱입니다. 프론트엔드는 모든 동적 작업을 JSON API로 수행하고, 백엔드는 Pydantic 모델을 통해 스토리 온톨로지와 원고 상태를 검증합니다.

## 서버 계층

### `plotforge/app.py`

`create_app()`은 모든 라우트와 의존성을 구성하는 앱 팩토리입니다.

- 정적 파일은 `/static`에 마운트합니다.
- 루트 화면은 `templates/index.html`을 반환합니다.
- `workspace_json_path`를 전달하면 단일 JSON 워크스페이스 모드로 실행합니다.
- `PLOTFORGE_WORKSPACE_JSON`이 없으면 내장 워크스페이스 레지스트리를 사용합니다.
- `codex_service`를 주입하면 테스트 또는 대체 AI 서비스로 교체할 수 있습니다.

앱의 기본 전역 인스턴스는 다음 코드 경로에서 생성됩니다.

```python
app = create_app()
```

테스트는 이 구조를 사용해 실제 Codex 네트워크 호출 없이 스텁 서비스를 주입합니다.

### `plotforge/ontology.py`

도메인 모델의 기준 계층입니다.

- `TimelineSpan`: 장 번호 범위를 표현하고 현재 장 포함 여부를 계산합니다.
- `Character`, `Faction`, `Place`: 식별 가능한 설정 노드입니다.
- `Relation`: 설정 노드 사이의 관계와 공개 범위를 표현합니다.
- `KnowledgeFact`: 누가 어떤 사실을 언제부터 알고 있는지 표현합니다.
- `Event`: 사건, 참여자, 장소, 결과를 표현합니다.
- `Scene`: 장면의 시점 인물, 참여자, 목표, 갈등, 공개 사실을 표현합니다.
- `StoryWorkspace`: 위 모델을 묶고 장면 검증과 요약을 제공합니다.

`StoryWorkspace.validate_scene()`은 현재 구현에서 두 가지 문제를 감지합니다.

- `dead_participant`: 해당 장 이전에 사망 처리된 인물이 장면 참여자로 등장함
- `pov_knowledge_leak`: 시점 인물이 그 장에서 모르는 사실이 공개됨

컬렉션 필드는 dict와 list 입력을 모두 받아들입니다. 외부 JSON, 내장 seed, 테스트 fixture가 같은 모델로 정규화되도록 하기 위한 설계입니다.

### `plotforge/workspaces.py`

작가용 워크스페이스의 상태 저장 계층입니다.

주요 책임은 다음과 같습니다.

- 내장 워크스페이스 `royal-mystery`, `star-archive` 구성
- 사용자 생성 워크스페이스 등록
- 회차 원고 저장과 버전 기록
- AI 수정 미리보기와 적용
- 원고 텍스트의 설정 영향 분석
- 온톨로지 후보 승인/반려 상태 관리
- 설정 단서 상태 관리
- 그래프 표시용 노드, 엣지, 타임라인 payload 구성

런타임 상태는 메모리에 캐시하고, 저장 가능한 변경은 `custom_workspaces.json`에 기록합니다. 저장 대상에는 다음이 포함됩니다.

- 사용자 생성 워크스페이스
- 회차 원고 override
- 추가 회차 원고
- 온톨로지 후보 승인/반려 결정
- AI가 추출한 온톨로지 후보
- 설정 단서 상태 override

### `plotforge/codex.py`

Codex 연동 어댑터입니다.

주요 책임은 다음과 같습니다.

- Hermes 인증 저장소에서 Codex 런타임 인증 정보 획득
- Hermes CLI를 통해 사용 가능한 모델 목록 확인
- 환경 변수 기반 모델 선택
- Responses API 스트리밍 응답 수집
- 모델 응답에서 JSON 객체 추출
- 설정 설계, 장면 생성, 워크스페이스 Q&A, 온톨로지 대화, 현재 화 집필, 시장 조사 기반 집필 시퀀스 실행

모델 응답은 Pydantic 결과 모델로 검증됩니다. JSON 추출에 실패하거나 필수 필드가 누락되면 호출부에서 예외가 발생하며, `/api/ai/codex/status`는 연결 실패 사유를 `error`에 담아 반환합니다.

## 프론트엔드 구조

### 화면 구성

`templates/index.html`은 다음 큰 영역을 제공합니다.

- `ide-activity-bar`: 원고, 설정, 관계, 현재 화, 변화 분석으로 이동하는 아이콘 바
- `ide-context-bar`: 현재 작품, 선택 원고, 설정 후보 수를 고정 표시하는 컨텍스트 바
- `ide-explorer`: 작품 선택, 원고 탐색기, 탭 네비게이션
- `ide-editor-stage`: 워크스페이스, 설정/관계, 집필 작업실, AI 집필, 변화 분석 패널
- `ide-assistant-rail`: 선택한 회차의 AI 설정 루프, 설정 맥락, 장면, 문제, AI 수정, 모순 검사, 설정 변화 감지 보조 패널
- `ide-status-bar`: 현재 작품, 선택 원고 버전, 후보 상태를 요약하는 하단 상태 영역

### 브라우저 상태

`static/app.js`는 서버 상태를 가져와 브라우저 메모리 상태로 유지합니다.

- `activeWorkspaceId`: 현재 작품
- `workspaceData`: 현재 워크스페이스 상세 payload
- `selectedWritingId`: 중앙 편집기에 열린 회차 원고
- `lastAiArtifact`: AI 설계 또는 생성 결과를 후속 Q&A에 전달하기 위한 최근 산출물
- 탭, 액티비티 바, 리사이즈 상태

선택 원고가 바뀌면 `renderIdeContextBar()`, `renderWritingOntologyLoop()`, `renderWritingContextDeck()`이 같은 `workspacePayload`에서 상태를 다시 계산합니다. 이 구조는 “원고 작성 → 설정 추출 → 후보 검토 → 설정 기반 이어쓰기”를 별도 화면 탐색 없이 한 패널에서 이어가게 하기 위한 것입니다.

설정/관계 탭은 `renderSettingMap()` 안에서 설정 운영 콘솔, `renderSettingIndex()` 기반 설정 인덱스, 검색/필터, 관계 돋보기, 사건/장면 연결, 설정 목록, 지식 목록을 한 번에 구성합니다. 검색어와 필터 상태는 `settingMapQuery`, `settingMapFilter`에 보존되고, 선택 화 필터는 현재 원고의 등장 설정과 지식 변화를 기준으로 관계·사건·장면을 좁힙니다.

서버 상태를 바꾸는 작업은 API 호출 이후 다시 워크스페이스를 로드하거나, 응답 payload로 해당 영역을 갱신합니다.

### 스타일 원칙

`static/styles.css`는 장편 집필 도구에 맞춰 정보 밀도와 반복 작업 효율을 우선합니다.

- 중앙 원고 편집기는 세로 공간을 최대한 확보합니다.
- 보조 기능은 우측 rail의 접이식 패널에 둡니다.
- AI 설정 루프와 선택 화 맥락은 접기 전에 먼저 보이는 고정 카드로 둡니다.
- 설정/관계 탭은 운영 콘솔과 설정 인덱스를 먼저 배치해 후보, 선택 화 맥락, 장면 검증 상태와 설정별 관계·지식·등장 화를 바로 판단하게 합니다.
- 모바일에서는 빠른 이동 nav와 touch-safe 높이를 사용합니다.
- 긴 결과 영역은 `max-height`와 내부 스크롤로 제한해 레이아웃이 늘어지지 않게 합니다.

## 데이터 흐름

### 워크스페이스 로딩

```mermaid
sequenceDiagram
  participant UI as 브라우저
  participant API as FastAPI
  participant WS as workspaces.py
  participant Store as custom_workspaces.json

  UI->>API: GET /api/workspaces
  API->>WS: list_workspaces()
  WS->>Store: 저장된 override 로드
  WS-->>API: 워크스페이스 목록
  API-->>UI: JSON
  UI->>API: GET /api/workspaces/{workspace_id}
  API->>WS: workspace_payload(workspace_id)
  WS-->>API: 설정, 원고, 후보, 그래프
  API-->>UI: JSON
```

### 원고 저장과 버전 기록

```mermaid
sequenceDiagram
  participant UI as 브라우저
  participant API as FastAPI
  participant WS as workspaces.py
  participant Store as custom_workspaces.json

  UI->>API: PUT /api/workspaces/{workspace_id}/writings/{writing_id}
  API->>WS: update_writing()
  WS->>WS: 기존 본문을 versions[0]에 보존
  WS->>Store: writing_overrides 저장
  WS-->>API: 갱신된 writing payload
  API-->>UI: JSON
```

원고 수정은 기존 값을 덮어쓰기 전에 현재 title, body, revision, saved_at, change_note를 버전 기록으로 남깁니다.

### 온톨로지 후보 승인 흐름

```mermaid
sequenceDiagram
  participant UI as 브라우저
  participant API as FastAPI
  participant WS as workspaces.py
  participant Store as custom_workspaces.json

  UI->>API: POST /api/workspaces/{workspace_id}/ontology-candidates/{candidate_id}/approve
  API->>WS: decide_ontology_candidate(workspace_id, candidate_id, "approved")
  WS->>Store: ontology_decisions 저장
  WS-->>API: 승인된 candidate
  API-->>UI: JSON
  UI->>API: GET /api/workspaces/{workspace_id}
  API-->>UI: 승인 후보가 반영된 graph payload
```

승인/반려된 후보는 기본 후보 목록에서 사라지고, 승인된 후보는 그래프 payload에 후보 기반 노드 또는 엣지로 반영됩니다.

## 저장 모드

| 모드 | 조건 | 특징 |
| --- | --- | --- |
| 내장 레지스트리 모드 | `PLOTFORGE_WORKSPACE_JSON` 없음 | `royal-mystery`, `star-archive`와 custom 저장소를 함께 사용 |
| 단일 JSON 모드 | `PLOTFORGE_WORKSPACE_JSON` 지정 또는 `create_app(workspace_json_path="/absolute/path/workspace.json")` | 하나의 `StoryWorkspace` JSON만 로드하며 레지스트리 API 일부와 의미가 다름 |
| 테스트 주입 모드 | `create_app(codex_service=StubService())` | 외부 Codex 호출 없이 API 계약 검증 가능 |

## 확장 지점

- 새 온톨로지 노드 유형: `EntityNode`의 discriminator union에 모델을 추가하고 payload 변환 함수를 확장합니다.
- 새 검증 규칙: `StoryWorkspace.validate_scene()` 또는 원고 수준 검증 함수에 규칙을 추가하고 테스트를 보강합니다.
- 새 AI 워크플로우: `CodexService` 프로토콜, 요청/응답 모델, `PlotForgeCodexService` 구현, FastAPI 라우트, UI 호출을 함께 추가합니다.
- 저장 백엔드 변경: `workspaces.py`의 `_load_custom_workspaces()`와 `_save_custom_workspaces()` 경계를 유지하면 JSON 파일 대신 DB로 교체할 수 있습니다.

## 현재 설계상의 주의점

- `workspaces.py`는 메모리 전역 상태를 사용하므로 다중 프로세스 운영에서는 저장 파일 경합을 고려해야 합니다.
- `custom_workspaces.json` 쓰기는 단일 파일 write입니다. 높은 동시 쓰기 부하를 목표로 한 구현은 아닙니다.
- Codex 호출은 외부 인증과 네트워크 상태에 의존합니다. UI는 상태 엔드포인트로 연결 가능 여부를 먼저 확인합니다.
- 단일 JSON 모드는 정적 워크스페이스 검증과 재현에 적합하며, 다중 작품 레지스트리 기능과 같은 운영 경로로 보지 않습니다.
