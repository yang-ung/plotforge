# PlotForge API

기본 주소는 로컬 실행 기준 `http://127.0.0.1:8000`입니다. 모든 JSON 요청은 `Content-Type: application/json` 헤더를 사용합니다.

## 공통 규칙

- 성공 응답은 JSON 객체입니다.
- 존재하지 않는 워크스페이스, 장면, 원고, 후보는 `404`를 반환합니다.
- Pydantic 검증 실패는 FastAPI 기본 `422` 응답을 반환합니다.
- 온톨로지 후보의 상태는 `pending`, `approved`, `rejected` 중 하나입니다.
- 원고 저장은 기존 원고를 `versions` 배열의 첫 항목으로 보존하고 `revision`을 증가시킵니다.

## 상태와 화면

| Method | Path | 설명 |
| --- | --- | --- |
| `GET` | `/` | 한국어 집필 IDE HTML을 반환합니다. |
| `GET` | `/api/health` | 앱 상태와 현재 로드된 워크스페이스 이름을 반환합니다. |

### `GET /api/health`

응답 예시:

```json
{
  "status": "ok",
  "workspace": "왕궁 독살 미스터리"
}
```

## 워크스페이스

| Method | Path | 설명 |
| --- | --- | --- |
| `GET` | `/api/workspaces` | 사용 가능한 작품 목록을 반환합니다. |
| `POST` | `/api/workspaces` | 새 작품 워크스페이스를 생성합니다. |
| `GET` | `/api/workspaces/{workspace_id}` | 작품의 설정, 원고, 후보, 그래프 payload를 반환합니다. |
| `GET` | `/api/workspace` | 레거시 단일 워크스페이스 payload를 반환합니다. 레지스트리 모드에서는 `royal-mystery`를 반환합니다. |

### `POST /api/workspaces`

요청:

```json
{
  "name": "안개 항구의 계약자들",
  "premise": "안개가 기억을 거래하는 항구 도시에서 실종된 계약서를 추적한다.",
  "genre": "어반 판타지 미스터리",
  "focus": "계약·기억·관계 변화 검증",
  "characters": [
    "서윤: 기억 감정사",
    "도겸: 항구 경비대장"
  ],
  "factions": [
    "등대 조합: 기억 거래를 관리하는 세력"
  ],
  "places": [
    "안개 항구: 기억 거래가 이루어지는 도시"
  ],
  "core_relations": [
    "서윤은 도겸을 불신하지만 사건 해결을 위해 협력한다."
  ],
  "initial_knowledge": [
    "실종된 계약서는 살아 있는 기억을 담고 있다."
  ],
  "opening_scenes": [
    "서윤이 빈 계약서에서 낯선 목소리를 듣는다."
  ],
  "plot_hooks": [
    "등대 불빛이 꺼질 때마다 누군가의 기억이 사라진다."
  ]
}
```

응답은 `GET /api/workspaces/{workspace_id}`와 같은 상세 payload입니다.

### 워크스페이스 상세 payload

주요 최상위 필드:

| 필드 | 의미 |
| --- | --- |
| `id` | 워크스페이스 ID |
| `project` | 작품 이름, 전제, 장르, 집중 영역 |
| `summary` | 설정 수, 관계 수, 지식 수, 사건 수, 장면 수 |
| `entities` | 인물, 세력, 장소 payload |
| `relations` | 관계와 표시용 이름/라벨 |
| `knowledge_facts` | 지식 보유자와 사실 |
| `events` | 사건, 참여자, 장소 |
| `scenes` | 장면과 장면별 검증 이슈 |
| `scene_validation_issues` | 전체 장면 검증 이슈 |
| `writings` | 화별 원고와 영향 분석 |
| `story_hooks` | 작가가 추적할 미해결 설정 단서 |
| `ontology_candidates` | 검토 대기 온톨로지 후보 |
| `graph` | 설정 관계 맵 렌더링용 노드, 엣지, 필터, 타임라인 |

## 원고와 변화 분석

| Method | Path | 설명 |
| --- | --- | --- |
| `POST` | `/api/workspaces/{workspace_id}/analyze-text` | 임의 원고 텍스트가 현재 설정과 어떻게 연결되는지 분석합니다. |
| `PUT` | `/api/workspaces/{workspace_id}/writings/{writing_id}` | 회차 원고를 저장하고 버전을 남깁니다. |
| `POST` | `/api/workspaces/{workspace_id}/writings/{writing_id}/paragraph-edit` | 지정 문단을 규칙 기반으로 수정 미리보기 또는 적용합니다. |
| `POST` | `/api/workspaces/{workspace_id}/writings/{writing_id}/ai-edit` | 원고 전체를 현재 설정 맥락으로 수정 미리보기 또는 적용합니다. |
| `POST` | `/api/workspaces/{workspace_id}/writings/{writing_id}/ontology-extract` | 원고에서 설정 변화 후보를 추출합니다. |
| `GET` | `/api/workspaces/{workspace_id}/writings/{writing_id}/consistency-check` | 장면 연결, 후보 처리, 설정 연결 밀도를 점검합니다. |
| `POST` | `/api/workspaces/{workspace_id}/writings/current-episode` | 선택 회차를 현재 설정 맥락으로 다시 작성합니다. |
| `POST` | `/api/workspaces/{workspace_id}/writings/next-episode` | 현재 구현에서는 `current-episode`와 같은 생성 함수를 사용합니다. |

### `POST /api/workspaces/{workspace_id}/analyze-text`

요청:

```json
{
  "title": "북문 대면",
  "body": "아린은 북문에서 시온을 불신했다. 시온은 왕이 독살되었다는 사실을 알고 있었다.",
  "scene_id": "scene_gate"
}
```

응답 주요 필드:

| 필드 | 의미 |
| --- | --- |
| `impact.referenced_entities` | 원고에 언급된 설정 노드 |
| `impact.relation_changes` | 관계 변화로 감지된 표현 |
| `impact.knowledge_changes` | 지식 변화로 감지된 표현 |

### `PUT /api/workspaces/{workspace_id}/writings/{writing_id}`

요청:

```json
{
  "title": "2화 · 북문 아래의 재추궁",
  "body": "아린은 북문에서 시온을 다시 불신했다. 시온은 왕이 독살되었다는 사실을 끝내 인정했다.",
  "change_note": "시온의 인정 장면을 강화"
}
```

응답:

```json
{
  "workspace_id": "royal-mystery",
  "writing": {
    "id": "episode_royal_02",
    "episode": 2,
    "title": "2화 · 북문 아래의 재추궁",
    "scene_id": "scene_gate",
    "chapter": 7,
    "body": "아린은 북문에서 시온을 다시 불신했다. 시온은 왕이 독살되었다는 사실을 끝내 인정했다.",
    "ontology_changes": [
      {
        "change_type": "수정",
        "target_type": "관계",
        "target_name": "시온 → 은폐 → 독살 정황",
        "description": "시온이 독살 사실을 알고도 숨긴 정황을 별도 관계 후보로 검토한다."
      },
      {
        "change_type": "추가",
        "target_type": "사건",
        "target_name": "북부파 밀사 도주",
        "description": "북부파 밀사가 다음 추적 장면의 원인이 된다."
      }
    ],
    "revision": 2,
    "updated_at": "2026-05-17T07:41:27Z",
    "versions": [
      {
        "revision": 1,
        "title": "2화 · 북문 아래의 추궁",
        "body": "아린은 북문에서 시온을 불신했다. 시온은 왕이 독살되었다는 사실을 알고 있었지만 침묵했다. 북부파의 밀사가 성문 밖으로 사라졌다.",
        "saved_at": "2026-05-17T07:41:27Z",
        "change_note": "시온의 인정 장면을 강화"
      }
    ],
    "impact": {
      "referenced_entities": [
        {
          "entity_id": "char_arin",
          "name": "아린",
          "type_label": "인물"
        },
        {
          "entity_id": "char_sion",
          "name": "시온",
          "type_label": "인물"
        },
        {
          "entity_id": "place_gate",
          "name": "북문",
          "type_label": "장소"
        }
      ],
      "relation_changes": [
        {
          "relation_id": "rel_arin_sion",
          "subject_id": "char_arin",
          "subject_name": "아린",
          "predicate": "불신",
          "object_id": "char_sion",
          "object_name": "시온",
          "change_type": "강화/언급"
        }
      ],
      "knowledge_changes": [
        {
          "fact_id": "know_arin_poison",
          "knower_id": "char_arin",
          "knower_name": "아린",
          "fact": "왕은 독살되었다",
          "change_type": "드러남/강조"
        }
      ],
      "summary": "설정 3개, 관계 변화 1개, 지식 변화 1개 감지"
    }
  }
}
```

시간 값은 실제 저장 시점의 UTC ISO 문자열로 생성됩니다.

### `POST /api/workspaces/{workspace_id}/writings/{writing_id}/ai-edit`

요청:

```json
{
  "instruction": "시온의 동요를 더 선명하게",
  "apply": false
}
```

`apply`가 `false`이면 미리보기만 반환하고 저장하지 않습니다. `true`이면 `update_writing()`을 통해 버전 기록과 함께 저장합니다.

응답 주요 필드:

| 필드 | 의미 |
| --- | --- |
| `original_body` | 기존 원고 |
| `revised_body` | 수정 결과 |
| `diff` | before/after 문자열 |
| `conflict_issues` | 수정 결과에서 감지한 충돌 |
| `ontology_update_candidates` | 수정 결과에서 추출한 설정 후보 |
| `agent_context` | AI 또는 규칙 기반 수정에 전달된 설정 맥락 |
| `writing` | `apply=true`일 때만 포함되는 저장 결과 |

### `POST /api/workspaces/{workspace_id}/writings/{writing_id}/ontology-extract`

요청:

```json
{
  "instruction": "이 회차 원고에서 신규/변경/충돌 온톨로지 후보를 추출",
  "model": "gpt-5.4-mini"
}
```

응답 주요 필드:

| 필드 | 의미 |
| --- | --- |
| `answer` | Agent의 사람이 읽는 요약 |
| `writing` | 분석 대상 원고 payload |
| `context` | 전달된 온톨로지와 원고 맥락 |
| `extracted_candidates` | 저장된 검토 대기 후보 |
| `conflicts` | Agent가 반환한 충돌/확인 필요 항목 |
| `workflow` | UI 표시용 단계 |

### `GET /api/workspaces/{workspace_id}/writings/{writing_id}/consistency-check`

응답 주요 필드:

| 필드 | 의미 |
| --- | --- |
| `verdict` | 전체 판정 |
| `metrics` | 참조 설정 수, 관계 변화 수, 지식 변화 수, 대기 후보 수, 경고 수 |
| `checks` | 장면 연결, pending 후보, 설정 연결 밀도 등 세부 점검 |
| `pending_candidates` | 이 화와 연결된 검토 대기 후보 |
| `next_actions` | 작가가 다음에 처리할 일 |

## 설정 후보와 단서

| Method | Path | 설명 |
| --- | --- | --- |
| `POST` | `/api/workspaces/{workspace_id}/ontology-candidates/{candidate_id}/approve` | 후보를 승인합니다. |
| `POST` | `/api/workspaces/{workspace_id}/ontology-candidates/{candidate_id}/reject` | 후보를 반려합니다. |
| `PUT` | `/api/workspaces/{workspace_id}/ontology-candidates/{candidate_id}` | JSON body의 `status`로 승인 또는 반려합니다. |
| `PUT` | `/api/workspaces/{workspace_id}/story-hooks/{hook_id}` | 설정 단서 상태와 메모를 갱신합니다. |
| `POST` | `/api/workspaces/{workspace_id}/ontology-agent/chat` | 전체 설정과 대화 기록을 함께 전달해 온톨로지 Agent와 대화합니다. |

### `PUT /api/workspaces/{workspace_id}/ontology-candidates/{candidate_id}`

요청:

```json
{
  "status": "approved"
}
```

`status`는 `approved` 또는 `rejected`만 허용됩니다.

### `PUT /api/workspaces/{workspace_id}/story-hooks/{hook_id}`

요청:

```json
{
  "status": "resolved",
  "note": "3화에서 발신자 단서를 회수"
}
```

허용 상태:

| status | 표시 라벨 |
| --- | --- |
| `open` | 미회수 |
| `active` | 진행 중 |
| `resolved` | 회수 완료 |
| `dropped` | 폐기 |

### `POST /api/workspaces/{workspace_id}/ontology-agent/chat`

요청:

```json
{
  "prompt": "익명 편지의 전달자를 왕실 서기관으로 추가하고, 발신자는 아직 모르는 상태로 분리해줘.",
  "conversation_history": [
    {
      "role": "assistant",
      "content": "이전에는 북문 밀사를 논의했습니다."
    }
  ],
  "model": "gpt-5.4-mini"
}
```

응답 주요 필드:

| 필드 | 의미 |
| --- | --- |
| `answer` | Agent 응답 |
| `conversation_history` | 최근 대화와 이번 응답이 결합된 기록 |
| `context` | 전달된 설정/원고 맥락 |
| `writings_context_delivered` | 회차 원고 맥락 전달 여부 |
| `extracted_candidates` | 응답 JSON에서 분리해 저장한 후보 |

## 장면 검증

| Method | Path | 설명 |
| --- | --- | --- |
| `GET` | `/api/scenes/{scene_id}/validation` | 레거시 장면 검증 엔드포인트입니다. 현재 워크스페이스에서 장면 ID를 찾아 검증합니다. |

응답:

```json
{
  "scene_id": "scene_gate",
  "issues": [
    {
      "code": "pov_knowledge_leak",
      "scene_id": "scene_gate",
      "entity_id": "char_arin",
      "fact": "아린은 왕의 사생아다",
      "chapter": 7
    }
  ]
}
```

## Codex AI

| Method | Path | 설명 |
| --- | --- | --- |
| `GET` | `/api/ai/codex/status` | Codex 인증, 모델 목록, 기본 모델 상태를 반환합니다. |
| `POST` | `/api/ai/generate` | 설정 또는 장면 초안을 생성합니다. 현재 UI는 장면 생성 중심입니다. |
| `POST` | `/api/ai/workspaces/design` | 짧은 브리프를 새 워크스페이스 설계안으로 확장합니다. |
| `POST` | `/api/ai/workspaces/chat` | 현재 워크스페이스 또는 최근 AI 산출물에 대해 이어서 대화합니다. |
| `POST` | `/api/ai/workflows/scene` | 계획가, 집필가, 검토자 흐름으로 장면을 생성합니다. |
| `POST` | `/api/ai/workflows/market-writing` | 시장 조사, 집필 전략, 설정 기반 집필, 편집 업데이트 순서로 회차 초안을 생성합니다. |

### `GET /api/ai/codex/status`

성공 예시:

```json
{
  "connected": true,
  "provider": "openai-codex",
  "source": "hermes-auth-store",
  "base_url": "https://chatgpt.com/backend-api/codex",
  "default_model": "gpt-5.4-mini",
  "available_models": [
    "gpt-5.5",
    "gpt-5.4",
    "gpt-5.4-mini"
  ],
  "auth_mode": "chatgpt",
  "error": null
}
```

실패 예시:

```json
{
  "connected": false,
  "provider": "openai-codex",
  "source": "",
  "base_url": null,
  "default_model": null,
  "available_models": [],
  "auth_mode": null,
  "error": "Hermes Codex OAuth helper를 찾지 못했습니다. Hermes 로그인 상태를 확인하세요."
}
```

### `POST /api/ai/generate`

장면 생성 요청:

```json
{
  "mode": "scene",
  "prompt": "북문에서 아린이 시온을 추궁하는 장면을 써줘.",
  "model": "gpt-5.4-mini",
  "chapter": 4,
  "pov_character_id": "char_arin"
}
```

`mode=scene`일 때 `chapter`와 `pov_character_id`는 필수입니다.

### `POST /api/ai/workspaces/design`

요청:

```json
{
  "prompt": "기억을 거래하는 항구 도시에서 실종된 계약서를 추적하는 어반 판타지 미스터리",
  "model": "gpt-5.4-mini"
}
```

응답 주요 필드:

| 필드 | 의미 |
| --- | --- |
| `blueprint.title` | 워크스페이스 제목 |
| `blueprint.premise` | 작품 전제 |
| `blueprint.characters` | 초기 인물 |
| `blueprint.factions` | 초기 세력 |
| `blueprint.places` | 초기 장소 |
| `blueprint.core_relations` | 핵심 관계 |
| `blueprint.initial_knowledge` | 초기 지식 |
| `blueprint.opening_scenes` | 오프닝 장면 |
| `blueprint.plot_hooks` | 독자 약속과 단서 |
| `sequence` | UI 표시용 설계 단계 |

### `POST /api/ai/workflows/scene`

요청:

```json
{
  "scene_id": "scene_interrogation",
  "prompt": "아린의 죄책감과 시온의 동요를 더 강하게 드러내줘.",
  "model": "gpt-5.4-mini"
}
```

응답은 `plan`, `draft`, `review`, `raw_plan_text`, `raw_draft_text`, `raw_review_text`를 포함합니다.

### `POST /api/ai/workflows/market-writing`

요청:

```json
{
  "workspace_id": "royal-mystery",
  "episode_id": "episode_royal_02",
  "prompt": "2화의 후킹을 강화하고 독살 단서를 선명하게 만들어줘.",
  "model": "gpt-5.4-mini"
}
```

응답은 시장 조사 메타데이터, 집필 전략, 장면 초안, 편집 업데이트를 순서대로 반환합니다.

## 오류 처리 기준

| 상황 | 응답 |
| --- | --- |
| 알 수 없는 워크스페이스 | `404 {"detail": "workspace not found"}` 또는 라우트별 상세 메시지 |
| 알 수 없는 원고 | `404 {"detail": "workspace or writing not found"}` |
| 알 수 없는 장면 | `404 {"detail": "scene not found"}` |
| 알 수 없는 후보 action | `404 {"detail": "candidate action not found"}` |
| 필수 필드 누락 또는 타입 오류 | FastAPI `422` validation response |

라우트별 `detail` 문구는 `plotforge/app.py`의 예외 처리와 테스트를 기준으로 유지합니다.
