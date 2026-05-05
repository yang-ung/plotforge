# PlotForge Multi-Agent Scene Workflow Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Goal:** InkOS의 아이디어를 참고해 PlotForge에 Planner → Writer → Critic/Validator 기반의 멀티 에이전트 장면 집필 워크플로우를 추가한다.

**Architecture:** 기존 단일 `/api/ai/generate` 흐름은 유지하고, 별도의 `/api/ai/workflows/scene` 엔드포인트를 추가한다. 백엔드는 Codex 서비스 안에 planner/writer/critic 3단계 오케스트레이션을 넣고, 프론트엔드는 선택한 장면에 대해 계획·초안·검토 결과를 한 번에 보여주는 워크룸 패널을 추가한다.

**Tech Stack:** FastAPI, Pydantic, Jinja2, vanilla JS, Hermes ChatGPT Codex OAuth, pytest

---

### Task 1: Add failing API and service tests for scene workflow
**Objective:** 새 멀티 에이전트 워크플로우의 계약을 테스트로 고정한다.

**Files:**
- Modify: `tests/test_codex.py`
- Modify: `tests/test_app.py`

**Step 1:** `scene workflow` 응답 모델 기대값 테스트 추가
**Step 2:** 새 endpoint `/api/ai/workflows/scene` 테스트 추가
**Step 3:** 존재하지 않는 scene id에 대한 404 테스트 추가
**Step 4:** `PYTHONPATH=. pytest tests/test_codex.py tests/test_app.py -q` 실행 후 실패 확인

### Task 2: Implement backend multi-agent workflow models and orchestration
**Objective:** planner/writer/critic 단계를 오케스트레이션하는 Codex 서비스 기능을 추가한다.

**Files:**
- Modify: `plotforge/codex.py`
- Modify: `plotforge/app.py`

**Step 1:** `SceneWorkflowRequest`, `ScenePlan`, `SceneReview`, `SceneWorkflowResult` 모델 추가
**Step 2:** `CodexService` 프로토콜에 `generate_scene_workflow` 추가
**Step 3:** `PlotForgeCodexService.generate_scene_workflow()` 구현
**Step 4:** planner / writer / critic 프롬프트 빌더 추가
**Step 5:** app에 `/api/ai/workflows/scene` 추가
**Step 6:** 테스트 재실행 후 통과 확인

### Task 3: Add UI panel for multi-agent scene workroom
**Objective:** 선택한 장면에 대해 계획·초안·검토를 시각화하는 새 패널을 추가한다.

**Files:**
- Modify: `plotforge/templates/index.html`
- Modify: `plotforge/static/app.js`
- Modify: `plotforge/static/styles.css`

**Step 1:** scene selector + 추가 지시 입력 + 실행 버튼이 있는 워크플로우 패널 추가
**Step 2:** JS에서 `/api/ai/workflows/scene` 호출 및 결과 렌더링 추가
**Step 3:** planner / writer / critic 카드 스타일 추가
**Step 4:** 기존 단일 생성 기능은 유지

### Task 4: Verify locally and with real Codex OAuth
**Objective:** 테스트와 실제 생성 검증까지 마무리한다.

**Files:**
- No code changes required unless fixes needed

**Step 1:** `PYTHONPATH=. pytest -q`
**Step 2:** 로컬 uvicorn 실행
**Step 3:** 실제 scene workflow API를 한 번 호출해 planner/draft/review가 모두 오는지 확인
**Step 4:** 브라우저로 워크플로우 패널이 렌더링되는지 확인

### Task 5: Commit, push, and deploy if verification passes
**Objective:** 변경을 origin에 반영하고 OCI 서비스에 배포한다.

**Files:**
- Modify: deployment artifacts only if required by code changes

**Step 1:** git status 확인
**Step 2:** 의미 있는 커밋 메시지로 commit
**Step 3:** `git push origin main`
**Step 4:** OCI에 rsync/build/up 배포
**Step 5:** 공개 URL에서 endpoint 및 UI 재검증
