# PlotForge Novel Writing Workflow Roadmap

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Goal:** PlotForge를 세계관/온톨로지 검증 도구에서 실제 장편 소설을 계속 집필할 수 있는 작업실로 확장한다.

**Architecture:** 현재 FastAPI + Jinja + static JavaScript 구조를 유지한다. 기능은 탭 기반 UI 안에서 `장면/회차`, `AI 집필`, `변화 분석`, `온톨로지` 흐름을 연결하며, AI가 제안한 변경은 자동 반영하지 않고 승인 가능한 후보로 둔다.

**Tech Stack:** FastAPI, Jinja, vanilla JavaScript, CSS, pytest, Docker Compose on OCI.

---

## 핵심 TODO 4개

### 1. 원고 저장/편집/버전관리

**사용자 가치:** AI 초안을 일회성 결과가 아니라 실제 회차 원고로 저장하고 계속 고칠 수 있게 한다.

**필요 흐름:**

```text
AI 초안 생성
→ 사용자가 원고 편집
→ 회차 원고로 저장
→ 이전 버전 보관
→ 다음 회차/AI 작업에서 저장본 자동 참조
```

**구현 후보:**

- 회차 원고 저장 API 추가
- workspace별 writings runtime persistence 추가
- 원고 버전 히스토리 저장
- 저장 성공 후 회차 탭 즉시 갱신
- 저장본 기준 변화 분석 실행 버튼 추가

**우선 검증:**

- 원고 수정 후 새로고침/컨테이너 재시작 뒤에도 유지
- 이전 버전이 사라지지 않음
- AI 집필/분석이 최신 저장본을 참조

---

### 2. 온톨로지 업데이트 후보 승인/반려 + 그래프 diff

**사용자 가치:** AI가 제안한 설정/관계/지식 변화를 안전하게 검토하고 승인된 것만 세계관에 반영한다.

**필요 흐름:**

```text
AI 또는 변화 분석이 후보 제안
→ 후보 목록 표시
→ 사용자가 승인/반려
→ 승인된 후보만 Entity / Relation / Knowledge / State / Event에 반영
→ 반영 전후 그래프 diff 표시
```

**구현 후보:**

- `OntologyChangeCandidate` 모델 추가
- 후보 저장/목록/승인/반려 API 추가
- 후보 상태: `pending`, `approved`, `rejected`
- 승인 전후 graph snapshot/diff 생성
- UI에 “세계관에 반영”, “반려” 버튼 추가

**우선 검증:**

- 후보는 자동 반영되지 않음
- 승인한 후보만 workspace ontology에 반영
- 반려한 후보는 그래프/요약에 영향을 주지 않음
- diff에서 추가/수정/삭제가 구분됨

---

### 3. 장편 집필용 “다음 회차 작성” 루프

**사용자 가치:** 매번 새로 프롬프트를 쓰는 게 아니라, 지금까지의 원고와 온톨로지를 기반으로 다음 회차를 이어 쓴다.

**필요 흐름:**

```text
이전 회차 요약
→ 현재 온톨로지 상태
→ 미해결 떡밥
→ 인물별 목표/비밀
→ 이번 회차 목표 입력
→ 다음 회차 초안 생성
→ 편집/저장/변화 분석으로 연결
```

**구현 후보:**

- “다음 회차 작성” 패널 추가
- 이전 회차 요약/미해결 떡밥/유효 지식 자동 payload 구성
- AI 결과를 바로 원고 편집기로 넘기는 CTA 추가
- 생성 후 `lastAiArtifact`와 Q&A continuation에 연결

**우선 검증:**

- 선택 workspace의 최신 저장 원고를 참조
- chapter/time span이 맞는 온톨로지만 우선 반영
- 다음 회차 초안이 바로 저장/편집 흐름으로 이어짐

---

### 4. 작가용 편집기

**사용자 가치:** 생성 결과를 복사해서 외부 편집기로 옮기지 않고, PlotForge 안에서 문단 단위로 다듬고 검증한다.

**필요 흐름:**

```text
회차 원고 열기
→ 문단 선택
→ AI에게 선택 문단 수정 요청
→ 문체/톤 유지
→ 변경 전후 diff 확인
→ 적용/취소
→ 온톨로지 충돌 검사
```

**구현 후보:**

- 회차별 편집 textarea/editor 추가
- 선택 문단 AI 수정 API 추가
- rewrite options: 톤 유지, 속도감 강화, 대사 강화, 묘사 압축
- 변경 전후 diff 렌더링
- 적용 시 원고 저장/버전 생성
- 적용 전 온톨로지 충돌/새 후보 표시

**우선 검증:**

- 선택 문단만 바뀌고 나머지 원고는 유지
- 적용 전 diff를 볼 수 있음
- 취소 시 원고가 바뀌지 않음
- 적용 시 버전이 남음

---

## 권장 구현 순서

1. **원고 저장/편집/버전관리**
   - 모든 이후 기능의 기반.
2. **온톨로지 업데이트 후보 승인/반려 + 그래프 diff**
   - PlotForge의 차별화 핵심.
3. **다음 회차 작성 루프**
   - 실제 장편 집필 흐름 완성.
4. **작가용 편집기**
   - 매일 쓰는 UX로 고도화.

---

## 작업 원칙

- 한국어 UI 우선.
- TDD: 실패 테스트 작성 → 구현 → 통과 확인.
- 생성/수정 결과는 자동 반영하지 않고 사용자 승인 단계를 둔다.
- workspace별 데이터 분리를 유지한다.
- OCI 공개 배포까지 완료되어야 작업 완료로 본다.
- 공개 URL은 `https://pf.rsquared.kr`를 사용한다.

---

## 다음 착수 후보

### 1차 작업: 원고 저장/편집/버전관리

**목표:** `장면/회차` 탭에서 회차 원고를 수정하고 저장하면 workspace runtime data에 유지되며, AI/분석이 최신 저장본을 참조한다.

**예상 터치 파일:**

- `plotforge/workspaces.py`
- `plotforge/app.py`
- `plotforge/templates/index.html`
- `plotforge/static/app.js`
- `plotforge/static/styles.css`
- `tests/test_workspaces.py`
- 필요 시 `tests/test_codex.py`

**완료 기준:**

- `PYTHONPATH=. pytest -q` 통과
- 브라우저에서 회차 원고 수정/저장/새로고침 유지 확인
- OCI 배포 후 `https://pf.rsquared.kr`에서 동일 검증
