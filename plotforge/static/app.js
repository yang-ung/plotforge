let workspacePayload = null;
let workspaceIndex = null;
let codexStatus = null;
let activeWorkspaceId = 'royal-mystery';
let graphViewState = { chapter: null, filters: new Set(['character', 'faction', 'place', 'knowledge', 'source']) };
let focusedSettingId = null;
let selectedWritingId = null;
let lastAiArtifact = null;
let workspaceChatHistory = [];
let ontologyAgentHistory = [];
let dirtyWritingId = null;
const pendingAiEdits = new Map();

const API_FIELD_LABELS = {
  prompt: '요청 내용',
  episode_goal: '이번 화 목표',
  instruction: '수정 지시',
  title: '제목',
  body: '본문',
  name: '작품 이름',
  premise: '전제',
  chapter: '장 번호',
  pov_character_id: '시점 인물',
  scene_id: '대상 장면',
  episode_id: '대상 화',
};

function apiErrorMessage(status, data) {
  const detail = data?.detail;
  if (typeof detail === 'string' && detail) return detail;
  if (Array.isArray(detail) && detail.length) {
    const fields = [...new Set(detail.map(item => API_FIELD_LABELS[item.loc?.[item.loc.length - 1]] || item.loc?.[item.loc.length - 1]).filter(Boolean))];
    if (fields.length) return `${fields.join(', ')}을(를) 확인해 주세요.`;
  }
  if (status >= 500) return '서버에서 오류가 났어요. 잠시 후 다시 시도해 주세요.';
  return `요청이 실패했어요 (${status}).`;
}

async function fetchJson(url, options = {}) {
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    throw new Error('서버에 연결하지 못했어요. 네트워크를 확인해 주세요.');
  }
  const rawText = await response.text();
  let data = null;
  try {
    data = rawText ? JSON.parse(rawText) : null;
  } catch (error) {
    data = null;
  }
  if (response.status === 401 && !url.startsWith('/api/auth/')) {
    // Session expired or logged out elsewhere: go sign in again.
    window.location.href = '/login';
  }
  if (!response.ok) throw new Error(apiErrorMessage(response.status, data));
  return data;
}

async function logout() {
  if (!(await saveIfDirty())) return;
  try {
    await postJson('/api/auth/logout', {});
  } catch (error) {
    // Even if the server call fails, leave the page; the login page will sort it out.
  }
  window.location.href = '/login';
}

function postJson(url, body, method = 'POST') {
  return fetchJson(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
}

function errorText(error) {
  return error instanceof Error ? error.message : String(error);
}

const SUMMARY_LABELS = {
  approved_update_count: '승인된 설정',
  entity_count: '설정 수',
  relation_count: '연결 수',
  knowledge_count: '지식 수',
  event_count: '사건 수',
  scene_count: '장면 수',
};

async function loadWorkspaceIndex() {
  workspaceIndex = await fetchJson('/api/workspaces');
  const selector = document.getElementById('workspace-select');
  selector.innerHTML = workspaceIndex.workspaces
    .map(item => `<option value="${item.id}">${escapeHtml(item.name)}</option>`)
    .join('');
  selector.value = activeWorkspaceId;
  renderWorkspaceList(workspaceIndex.workspaces);
}

async function loadWorkspace(workspaceId = activeWorkspaceId) {
  const payload = await fetchJson(`/api/workspaces/${encodeURIComponent(workspaceId)}`);
  activeWorkspaceId = workspaceId;
  workspacePayload = payload;
  renderTopbarWorkspace(payload.project);
  if (!payload.writings?.some(writing => writing.id === selectedWritingId)) {
    selectedWritingId = payload.writings?.[0]?.id || null;
  }
  syncGraphToWriting(payload.writings?.find(writing => writing.id === selectedWritingId));

  renderProject(payload.project);
  renderSummary({ ...payload.summary, approved_update_count: payload.approved_updates?.length || 0 });
  renderSettingMap(payload);
  renderOntologyCandidates(payload.ontology_candidates || []);
  renderSceneCards(payload.scenes);
  renderIssues(payload.scene_validation_issues);
  renderExplorerWritingList(payload.writings || []);
  renderWritings(payload.writings);
  renderNextEpisodeLoop();
  initializeSceneDefaults(payload);
}

async function loadCodexStatus() {
  codexStatus = await fetchJson('/api/ai/codex/status');
  renderCodexStatus(codexStatus);
  populateModelOptions(codexStatus);
}

function activateMainTab(tabName) {
  const target = tabName || 'workspace';
  document.querySelectorAll('[data-tab-target]').forEach(button => {
    const active = button.dataset.tabTarget === target;
    button.classList.toggle('active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  document.querySelectorAll('[data-tab-panel]').forEach(panel => {
    const activePanel = panel.dataset.tabPanel === target;
    const collapsedCreatePanel = panel.id === 'workspace-create-section' && panel.dataset.createCollapsed === 'true';
    panel.classList.toggle('is-hidden', !activePanel || collapsedCreatePanel);
  });
  window.activePlotForgeTab = target;
  document.body.dataset.activeTab = target;
  // Keep the icon rail in step with the tab, unless the rail button already chosen points at this tab.
  const railButtons = [...document.querySelectorAll('[data-activity-target]')];
  if (!railButtons.some(button => button.classList.contains('active') && button.dataset.activityTarget === target)) {
    const match = railButtons.find(button => button.dataset.activityTarget === target);
    railButtons.forEach(button => button.classList.toggle('active', button === match));
  }
}

function toggleWorkspaceCreate(forceOpen = null) {
  const panel = document.getElementById('workspace-create-section');
  if (!panel) return;
  const shouldOpen = forceOpen === null ? panel.dataset.createCollapsed === 'true' : Boolean(forceOpen);
  panel.dataset.createCollapsed = shouldOpen ? 'false' : 'true';
  activateMainTab('workspace');
  if (shouldOpen) panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function initializeWorkspaceCreateToggle() {
  document.querySelectorAll('[data-open-workspace-create]').forEach(button => {
    button.addEventListener('click', () => toggleWorkspaceCreate(true));
  });
}

function initializeMainTabs() {
  document.querySelectorAll('[data-tab-target]').forEach(button => {
    button.addEventListener('click', () => {
      activateMainTab(button.dataset.tabTarget);
      // Show the new tab from its top (desktop scrolls inside .layout, mobile scrolls the page).
      document.querySelector('.ide-editor-stage .layout')?.scrollTo({ top: 0 });
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  });
  activateMainTab(window.activePlotForgeTab || 'writing');
}

function initializeActivityBar() {
  document.querySelectorAll('[data-activity-target]').forEach(button => {
    button.addEventListener('click', () => {
      activateMainTab(button.dataset.activityTarget);
      document.querySelectorAll('[data-activity-target]').forEach(item => item.classList.toggle('active', item === button));
      const target = document.getElementById(button.dataset.scrollTarget);
      target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  });
}

function initializePanelResizers() {
  const shell = document.querySelector('.plotforge-ide-shell');
  if (!shell) return;
  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
  document.querySelectorAll('[data-resize-handle]').forEach(handle => {
    handle.addEventListener('pointerdown', event => {
      event.preventDefault();
      const kind = handle.dataset.resizeHandle;
      const startX = event.clientX;
      const styles = getComputedStyle(shell);
      const startExplorer = parseFloat(styles.getPropertyValue('--explorer-width')) || 300;
      const startAssistant = parseFloat(styles.getPropertyValue('--assistant-width')) || 340;
      handle.setPointerCapture?.(event.pointerId);
      document.body.classList.add('is-resizing-panel');
      const onMove = moveEvent => {
        const delta = moveEvent.clientX - startX;
        if (kind === 'explorer') {
          shell.style.setProperty('--explorer-width', `${clamp(startExplorer + delta, 220, 460)}px`);
        } else if (kind === 'assistant') {
          shell.style.setProperty('--assistant-width', `${clamp(startAssistant - delta, 260, 520)}px`);
        }
      };
      const onUp = () => {
        document.body.classList.remove('is-resizing-panel');
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
      };
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp, { once: true });
    });
  });
}

function formatWritingFileName(writing) {
  const episode = writing.episode ?? writing.chapter ?? '-';
  const rawTitle = (writing.title || '').replace(/^\d+화 · /, '').trim();
  const title = rawTitle ? ` ${rawTitle}` : '';
  return `${episode}화${title}`;
}

function renderExplorerWritingList(writings) {
  const node = document.getElementById('explorer-writing-list');
  if (!node) return;
  const sorted = [...(writings || [])].sort((a, b) => (a.episode || a.chapter || 0) - (b.episode || b.chapter || 0));
  const items = sorted.map(writing => `
    <button class="explorer-writing-item ${writing.id === selectedWritingId ? 'active' : ''}" type="button" data-explorer-writing-id="${escapeHtml(writing.id)}" title="${escapeHtml(formatWritingFileName(writing))}">
      <span class="explorer-file-icon" aria-hidden="true">◇</span>
      <span class="explorer-writing-file">${escapeHtml(formatWritingFileName(writing))}</span>
    </button>
  `).join('');
  node.innerHTML = `
    ${items || '<p class="explorer-empty">아직 작성된 화가 없습니다.</p>'}
    <button class="explorer-new-writing" type="button" data-new-writing>+ 새 화 추가</button>
  `;
  node.querySelectorAll('[data-explorer-writing-id]').forEach(button => {
    button.addEventListener('click', () => selectWriting(button.dataset.explorerWritingId));
  });
  node.querySelector('[data-new-writing]')?.addEventListener('click', handleCreateWriting);
}

async function selectWriting(writingId) {
  if (writingId !== selectedWritingId && !(await saveIfDirty())) return;
  selectedWritingId = writingId;
  const writings = workspacePayload?.writings || [];
  syncGraphToWriting(writings.find(item => item.id === selectedWritingId));
  activateMainTab('writing');
  renderExplorerWritingList(writings);
  renderWritings(writings);
  renderSceneCards(workspacePayload?.scenes);
  renderNextEpisodeLoop();
  document.getElementById('writings-section')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

let creatingWriting = false;

async function handleCreateWriting() {
  if (creatingWriting) return;
  creatingWriting = true;
  let unlockEditors = () => {};
  try {
    if (!(await saveIfDirty())) return;
    unlockEditors = lockEditorsForNavigation();
    // Saving may re-render the explorer, so look the button up again.
    const button = document.querySelector('[data-new-writing]');
    if (button) {
      button.disabled = true;
      button.textContent = '새 화 만드는 중…';
    }
    const data = await postJson(`/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/writings`, {});
    selectedWritingId = data.writing.id;
    await loadWorkspace(activeWorkspaceId);
    activateMainTab('writing');
    const titleNode = document.getElementById(`writing-title-${data.writing.id}`);
    titleNode?.focus();
    titleNode?.select();
  } catch (error) {
    alert(`새 화를 만들지 못했어요: ${errorText(error)}`);
  } finally {
    unlockEditors();
    creatingWriting = false;
    const refreshed = document.querySelector('[data-new-writing]');
    if (refreshed) {
      refreshed.disabled = false;
      refreshed.textContent = '+ 새 화 추가';
    }
  }
}

async function handleDeleteWriting(writingId) {
  const writing = workspacePayload?.writings?.find(item => item.id === writingId);
  if (!writing) return;
  if ((workspacePayload.writings || []).length <= 1) {
    alert('작품에 화가 하나는 남아 있어야 해요.');
    return;
  }
  if (!confirm(`"${formatWritingFileName(writing)}"을(를) 삭제할까요? 원고와 버전 기록이 함께 지워져요.`)) return;
  try {
    await fetchJson(`/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/writings/${encodeURIComponent(writingId)}`, { method: 'DELETE' });
    if (dirtyWritingId === writingId) dirtyWritingId = null;
    pendingAiEdits.delete(writingId);
    if (selectedWritingId === writingId) selectedWritingId = null;
    await loadWorkspace(activeWorkspaceId);
  } catch (error) {
    alert(`삭제하지 못했어요: ${errorText(error)}`);
  }
}

async function handleDeleteWorkspace(workspaceId) {
  const item = workspaceIndex?.workspaces?.find(entry => entry.id === workspaceId);
  if (!item) return;
  if (workspaceIndex.workspaces.length <= 1) {
    alert('작품이 하나는 남아 있어야 해요. 새 작품을 만든 뒤 지워 주세요.');
    return;
  }
  if (!confirm(`"${item.name}" 작품을 삭제할까요? 설정과 모든 화의 원고가 함께 지워져요.`)) return;
  try {
    if (workspaceId === activeWorkspaceId) {
      if (!(await saveIfDirty())) return;
    }
    await fetchJson(`/api/workspaces/${encodeURIComponent(workspaceId)}`, { method: 'DELETE' });
    if (workspaceId === activeWorkspaceId) {
      dirtyWritingId = null;
      activeWorkspaceId = workspaceIndex.workspaces.find(entry => entry.id !== workspaceId).id;
      selectedWritingId = null;
    }
    await loadWorkspaceIndex();
    await loadWorkspace(activeWorkspaceId);
    markActiveWorkspace();
  } catch (error) {
    alert(`삭제하지 못했어요: ${errorText(error)}`);
  }
}

function markWritingDirty(writingId) {
  dirtyWritingId = writingId;
  if (pendingAiEdits.delete(writingId)) {
    const applyButton = document.querySelector(`[data-paragraph-apply-id="${CSS.escape(writingId)}"]`);
    if (applyButton) applyButton.disabled = true;
    const resultNode = document.getElementById(`paragraph-edit-result-${writingId}`);
    if (resultNode) resultNode.textContent = '원고가 바뀌어 이전 AI 미리보기는 취소했어요. 다시 미리보기를 만들어 주세요.';
  }
  const statusNode = document.getElementById(`writing-save-status-${writingId}`);
  if (statusNode) {
    statusNode.textContent = '저장 안 됨 · Ctrl+S';
    statusNode.classList.add('unsaved');
  }
}

async function saveIfDirty() {
  // Edits typed while a save is in flight keep the draft dirty; save again so
  // callers never navigate away from (and re-render over) unsaved text.
  for (let attempt = 0; attempt < 5; attempt += 1) {
    if (!dirtyWritingId) return true;
    if (!document.getElementById(`writing-body-${dirtyWritingId}`)) {
      dirtyWritingId = null;
      return true;
    }
    if (!(await saveWritingDraft(dirtyWritingId))) return false;
  }
  return !dirtyWritingId;
}

// Call after saveIfDirty() succeeds and before navigating away: text typed into
// the old editor while the next screen loads would otherwise be dropped.
function lockEditorsForNavigation() {
  const nodes = [...document.querySelectorAll('[id^="writing-body-"], [id^="writing-title-"]')]
    .filter(node => !node.readOnly);
  nodes.forEach(node => { node.readOnly = true; });
  return () => nodes.forEach(node => { if (node.isConnected) node.readOnly = false; });
}

function renderWorkspaceList(workspaces) {
  document.getElementById('workspace-list').innerHTML = workspaces.map(item => `
    <div class="workspace-card">
      <button class="workspace-chip" data-workspace-id="${escapeHtml(item.id)}" type="button">
        <strong>${escapeHtml(item.name)}</strong>
        <span>${escapeHtml(item.premise)}</span>
        <small>설정 ${item.summary.entity_count} · 연결 ${item.summary.relation_count} · 집필 장면 ${item.summary.scene_count}</small>
      </button>
      ${workspaces.length > 1 ? `<button type="button" class="danger-link workspace-delete" data-delete-workspace-id="${escapeHtml(item.id)}" aria-label="${escapeHtml(item.name)} 삭제">삭제</button>` : ''}
    </div>
  `).join('');
  document.querySelectorAll('[data-delete-workspace-id]').forEach(button => {
    button.addEventListener('click', () => handleDeleteWorkspace(button.dataset.deleteWorkspaceId));
  });

  document.querySelectorAll('.workspace-chip').forEach(button => {
    button.addEventListener('click', async () => {
      if (!(await saveIfDirty())) return;
      const unlockEditors = lockEditorsForNavigation();
      document.getElementById('workspace-select').value = button.dataset.workspaceId;
      try {
        await loadWorkspace(button.dataset.workspaceId);
      } finally {
        unlockEditors();
      }
      markActiveWorkspace();
    });
  });
  markActiveWorkspace();
}

function markActiveWorkspace() {
  document.querySelectorAll('.workspace-chip').forEach(button => {
    button.classList.toggle('active', button.dataset.workspaceId === activeWorkspaceId);
  });
}

function renderTopbarWorkspace(project) {
  const node = document.getElementById('topbar-workspace-name');
  if (!node || !project) return;
  node.textContent = project.name;
  node.title = project.premise || project.name;
  document.title = `${project.name} · PlotForge`;
}

function renderProject(project) {
  document.getElementById('project').innerHTML = `
    <div class="card">
      <h3>${escapeHtml(project.name)}</h3>
      <p>${escapeHtml(project.premise)}</p>
      <p class="muted">장르: ${escapeHtml(project.genre)}</p>
      <p class="muted">중점: ${escapeHtml(project.focus)}</p>
    </div>
  `;
}

function renderSummary(summary) {
  document.getElementById('summary').innerHTML = Object.entries(summary)
    .map(([key, value]) => `
      <div class="stat">
        <div class="stat-value">${value}</div>
        <div class="stat-label">${SUMMARY_LABELS[key] || key}</div>
      </div>
    `)
    .join('');
}

function renderSettingMap(payload) {
  const root = document.getElementById('setting-map');
  if (!root) return;
  const entities = payload?.entities || [];
  const relations = payload?.relations || [];
  const knowledge = payload?.knowledge_facts || [];
  const events = payload?.events || [];
  const scenes = payload?.scenes || [];
  const writings = payload?.writings || [];
  const membershipRelations = relations.filter(isMembershipRelation);
  const personRelations = relations.filter(relation => !isMembershipRelation(relation));
  const grouped = groupBy(entities, entity => entity.type_label || entity.entity_type || '설정');
  const focusCandidates = buildLensCandidates(entities, events, relations);
  if (!focusedSettingId || !focusCandidates.some(item => item.id === focusedSettingId)) {
    focusedSettingId = focusCandidates[0]?.id || null;
  }
  const approvedUpdates = payload?.approved_updates || [];
  root.innerHTML = `
    <div class="setting-overview-flow">
      <section class="setting-flow-section" aria-label="승인된 설정">
        <div class="setting-map-heading">
          <div>
            <h3>승인된 설정</h3>
            <p class="muted">후보에서 승인한 설정입니다. AI가 집필·수정할 때 확정 사실로 참고합니다.</p>
          </div>
          <span>${approvedUpdates.length}개</span>
        </div>
        <div class="setting-knowledge-list">
          ${approvedUpdates.length ? approvedUpdates.map(renderApprovedUpdateCard).join('') : '<div class="ghost-card">아직 승인한 설정이 없습니다. 아래 설정 업데이트 후보에서 승인하면 여기에 쌓입니다.</div>'}
        </div>
      </section>
      <section class="setting-flow-section" aria-label="관계와 소속">
        <div class="setting-map-heading">
          <div>
            <h3>관계와 소속</h3>
            <p class="muted">누구와 누구의 관계, 누가 어디 소속인지 문장처럼 읽습니다.</p>
          </div>
          <span>관계 ${relations.length}개</span>
        </div>
        <div class="setting-relation-list">
          ${membershipRelations.length ? `<div class="setting-subtitle">누가 어디 소속</div>${membershipRelations.map(renderSettingRelationCard).join('')}` : ''}
          ${personRelations.length ? `<div class="setting-subtitle">누구와 누구</div>${personRelations.map(renderSettingRelationCard).join('')}` : ''}
          ${relations.length ? '' : '<div class="ghost-card">등록된 관계가 없습니다.</div>'}
        </div>
      </section>
      ${renderSettingLens(payload, focusCandidates, focusedSettingId)}
      <section class="setting-flow-section" aria-label="사건과 장면 연결">
        <div class="setting-map-heading">
          <div>
            <h3>사건과 장면 연결</h3>
            <p class="muted">누구와 누구의 이벤트가 어디서 일어났고 어떤 장면으로 이어지는지 봅니다.</p>
          </div>
          <span>${events.length}사건 · ${scenes.length}장면</span>
        </div>
        <div class="setting-event-list">
          ${events.length ? events.map(event => renderSettingEventCard(event, scenes)).join('') : '<div class="ghost-card">등록된 사건이 없습니다.</div>'}
          ${scenes.length ? [...scenes].sort((a, b) => (a.chapter || 0) - (b.chapter || 0)).map(scene => renderSettingSceneCard(scene, writings)).join('') : ''}
        </div>
      </section>
      <section class="setting-flow-section" aria-label="설정 목록">
        <div class="setting-map-heading">
          <div>
            <h3>설정 목록</h3>
            <p class="muted">인물·세력·장소를 한 줄 흐름으로 훑습니다.</p>
          </div>
          <span>${entities.length}개</span>
        </div>
        <div class="setting-entity-groups">
          ${Object.entries(grouped).map(([label, items]) => renderSettingEntityGroup(label, items, relations, writings)).join('')}
        </div>
      </section>
      <section class="setting-flow-section" aria-label="지식과 비밀">
        <div class="setting-map-heading">
          <div>
            <h3>지식과 비밀</h3>
            <p class="muted">누가 무엇을 알고 있는지, 언제부터 유효한지 확인합니다.</p>
          </div>
          <span>${knowledge.length}개</span>
        </div>
        <div class="setting-knowledge-list">
          ${knowledge.length ? knowledge.map(renderSettingKnowledgeCard).join('') : '<div class="ghost-card">등록된 지식이 없습니다.</div>'}
        </div>
      </section>
    </div>
  `;
  root.querySelectorAll('[data-reopen-candidate-id]').forEach(button => {
    button.addEventListener('click', () => reopenOntologyCandidate(button.dataset.reopenCandidateId));
  });
  root.querySelectorAll('[data-setting-focus-id]').forEach(button => {
    button.addEventListener('click', () => {
      focusedSettingId = button.getAttribute('data-setting-focus-id');
      renderSettingMap(workspacePayload);
    });
  });
}

function renderApprovedUpdateCard(update) {
  return `
    <article class="setting-knowledge-card setting-list-row">
      <div class="setting-card-topline">
        <span class="badge">${escapeHtml(update.target_type || '설정')}</span>
        <span class="muted">${escapeHtml(update.change_type || '추가')}${update.episode ? ` · ${escapeHtml(update.episode)}화` : ''}</span>
      </div>
      <div class="setting-row-main">
        <h4>${escapeHtml(update.target_name || '')}</h4>
        ${update.description ? `<p class="muted">${escapeHtml(update.description)}</p>` : ''}
      </div>
      <div class="approved-update-actions">
        <button type="button" data-reopen-candidate-id="${escapeHtml(update.id)}" title="승인을 취소하고 다시 검토 대기로 돌립니다">승인 취소</button>
      </div>
    </article>
  `;
}

const EVENT_TYPE_LABELS = {
  murder: '살인',
  death: '죽음',
  lockdown: '봉쇄',
  battle: '전투',
  betrayal: '배신',
  disappearance: '실종',
  discovery: '발견',
};

function eventTypeLabel(eventType) {
  if (!eventType) return '사건';
  if (EVENT_TYPE_LABELS[eventType]) return `사건 · ${EVENT_TYPE_LABELS[eventType]}`;
  // AI-made workspaces may already use Korean types; hide unknown English ids.
  return /[가-힣]/.test(eventType) ? `사건 · ${eventType}` : '사건';
}

function buildLensCandidates(entities, events, relations) {
  const entityScores = entities.map(entity => ({
    id: entity.id,
    name: entity.name,
    label: entity.type_label || entity.entity_type || '설정',
    kind: 'entity',
    count: relations.filter(relation => relation.subject_id === entity.id || relation.object_id === entity.id).length,
  }));
  const eventScores = events.map(event => ({
    id: event.id,
    name: event.name,
    label: '사건',
    kind: 'event',
    count: (event.participant_ids || []).length + (event.consequence_ids || []).length,
  }));
  return [...entityScores, ...eventScores]
    .sort((a, b) => (b.count - a.count) || a.name.localeCompare(b.name, 'ko'));
}

function renderSettingLens(payload, candidates, focusId) {
  const entities = payload?.entities || [];
  const relations = payload?.relations || [];
  const events = payload?.events || [];
  const scenes = payload?.scenes || [];
  const knowledge = payload?.knowledge_facts || [];
  const entityById = new Map(entities.map(entity => [entity.id, entity]));
  const eventById = new Map(events.map(event => [event.id, event]));
  const focusCandidate = candidates.find(item => item.id === focusId) || candidates[0];
  if (!focusCandidate) return '';
  const focusEntity = entityById.get(focusCandidate.id);
  const focusEvent = eventById.get(focusCandidate.id);
  const spokes = focusEntity
    ? buildEntityLensSpokes(focusEntity, relations, events, scenes, knowledge)
    : buildEventLensSpokes(focusEvent, entityById, scenes, knowledge);
  const centerLabel = focusEntity?.type_label || (focusEvent ? eventTypeLabel(focusEvent.event_type) : focusCandidate.label);
  const centerSummary = focusEntity?.summary || (focusEvent ? `${focusEvent.chapter}장 · ${focusEvent.location_name || '장소 미정'}` : '');
  return `
    <section class="setting-flow-section setting-focus-lens" aria-label="관계 돋보기">
      <div class="setting-map-heading">
        <div>
          <h3>관계 돋보기</h3>
          <p class="muted">전체를 펼치지 않고 선택한 설정 주변의 관계만 가까이 봅니다.</p>
        </div>
        <span>중심 설정 ${escapeHtml(focusCandidate.name)}</span>
      </div>
      <div class="setting-focus-picker" aria-label="중심 설정 선택">
        ${candidates.slice(0, 10).map(item => `
          <button type="button" class="setting-focus-chip ${item.id === focusCandidate.id ? 'active' : ''}" data-setting-focus-id="${escapeHtml(item.id)}">
            <span>${escapeHtml(item.name)}</span><small>${escapeHtml(item.label)} · 연결 ${item.count}</small>
          </button>
        `).join('')}
      </div>
      <div class="setting-lens-map">
        <div class="setting-lens-center">
          <span class="badge">중심 설정</span>
          <h4>${escapeHtml(focusCandidate.name)}</h4>
          <p>${escapeHtml(centerLabel)}${centerSummary ? ` · ${escapeHtml(centerSummary)}` : ''}</p>
        </div>
        <div class="setting-lens-spokes" aria-label="주변 관계">
          <div class="setting-lens-spokes-title">주변 관계</div>
          ${spokes.length ? spokes.slice(0, 8).map(renderSettingLensSpoke).join('') : '<div class="ghost-card">연결된 주변 관계가 없습니다.</div>'}
        </div>
      </div>
    </section>
  `;
}

function buildEntityLensSpokes(entity, relations, events, scenes, knowledge) {
  const relationSpokes = relations
    .filter(relation => relation.subject_id === entity.id || relation.object_id === entity.id)
    .map(relation => {
      const outgoing = relation.subject_id === entity.id;
      return {
        type: isMembershipRelation(relation) ? '소속' : '관계',
        edge: relation.predicate_label || predicateLabel(relation.predicate),
        target: outgoing ? relation.object_name : relation.subject_name,
        detail: [relation.visibility_label || relation.visibility, spanLabel(relation.span)].filter(Boolean).join(' · '),
      };
    });
  const eventSpokes = events
    .filter(event => (event.participant_ids || []).includes(entity.id) || event.location_id === entity.id)
    .map(event => ({
      type: '사건',
      edge: (event.participant_ids || []).includes(entity.id) ? '참여' : '발생 장소',
      target: event.name,
      detail: `${event.chapter}장 · ${(event.participant_names || []).join(' · ')}`,
    }));
  const sceneSpokes = scenes
    .filter(scene => (scene.participant_ids || []).includes(entity.id) || scene.pov_character_id === entity.id || scene.location_id === entity.id)
    .map(scene => ({
      type: '장면',
      edge: scene.pov_character_id === entity.id ? '시점' : '등장',
      target: `${scene.chapter}장 ${scene.goal}`,
      detail: scene.location_name || scene.conflict || '',
    }));
  const knowledgeSpokes = knowledge
    .filter(fact => fact.knower_id === entity.id || String(fact.fact || '').includes(entity.name))
    .map(fact => ({
      type: '지식',
      edge: fact.knower_id === entity.id ? '알고 있음' : '관련 비밀',
      target: fact.fact,
      detail: [sourceLabel(fact.source || '미상'), spanLabel(fact.span)].filter(Boolean).join(' · '),
    }));
  return [...relationSpokes, ...eventSpokes, ...sceneSpokes, ...knowledgeSpokes];
}

function buildEventLensSpokes(event, entityById, scenes, knowledge) {
  if (!event) return [];
  const participantSpokes = (event.participant_ids || []).map(id => ({
    type: '인물',
    edge: '참여',
    target: entityById.get(id)?.name || id,
    detail: (event.participant_names || []).join(' · '),
  }));
  const locationSpoke = event.location_id ? [{
    type: '장소',
    edge: '발생 장소',
    target: entityById.get(event.location_id)?.name || event.location_name || event.location_id,
    detail: `${event.chapter}장`,
  }] : [];
  const linkedStoryItems = scenes
    .filter(scene => (event.consequence_ids || []).includes(`scene:${scene.id}`))
    .map(scene => ({
      type: '장면',
      edge: '이어지는 장면',
      target: `${scene.chapter}장 ${scene.goal}`,
      detail: scene.location_name || scene.conflict || '',
    }));
  const linkedKnowledge = knowledge
    .filter(fact => (event.consequence_ids || []).includes(`knowledge:${fact.id}`))
    .map(fact => ({
      type: '지식',
      edge: '남긴 단서',
      target: fact.fact,
      detail: fact.knower_name || '',
    }));
  return [...participantSpokes, ...locationSpoke, ...linkedStoryItems, ...linkedKnowledge];
}

function renderSettingLensSpoke(spoke) {
  return `
    <article class="setting-lens-spoke">
      <span class="badge">${escapeHtml(spoke.type)}</span>
      <div class="setting-lens-edge">${escapeHtml(spoke.edge)}</div>
      <strong>${escapeHtml(spoke.target)}</strong>
      ${spoke.detail ? `<p class="muted">${escapeHtml(spoke.detail)}</p>` : ''}
    </article>
  `;
}

function isMembershipRelation(relation) {
  return ['member_of', 'belongs_to', 'affiliated_with', 'located_in'].includes(relation.predicate);
}

function groupBy(items, getter) {
  return items.reduce((groups, item) => {
    const key = getter(item);
    groups[key] = groups[key] || [];
    groups[key].push(item);
    return groups;
  }, {});
}

function renderSettingEntityGroup(label, entities, relations, writings) {
  return `
    <div class="setting-entity-group">
      <div class="setting-group-title"><strong>${escapeHtml(label)}</strong><span>${entities.length}</span></div>
      <div class="setting-entity-list">
        ${entities.map(entity => renderSettingEntityCard(entity, relations, writings)).join('')}
      </div>
    </div>
  `;
}

function renderSettingEntityCard(entity, relations, writings) {
  const connected = relations.filter(relation => relation.subject_id === entity.id || relation.object_id === entity.id);
  const appearances = writings.filter(writing => writing.impact?.referenced_entities?.some(item => item.entity_id === entity.id));
  const importantAttrs = [
    ...(entity.desires || []).slice(0, 1).map(value => `욕망: ${value}`),
    ...(entity.secrets || []).slice(0, 1).map(value => `비밀: ${value}`),
    entity.ideology ? `이념: ${entity.ideology}` : '',
    entity.region ? `지역: ${entity.region}` : '',
  ].filter(Boolean);
  return `
    <article class="setting-entity-card setting-list-row">
      <div class="setting-card-topline">
        <span class="badge">${escapeHtml(entity.type_label || entity.entity_type || '설정')}</span>
        <span class="muted">연결 ${connected.length} · 등장 ${appearances.length}화</span>
      </div>
      <div class="setting-row-main">
        <h4>${escapeHtml(entity.name)}</h4>
        <p>${escapeHtml(entity.summary || '')}</p>
      </div>
      ${importantAttrs.length ? `<div class="setting-chip-row">${importantAttrs.map(item => `<span>${escapeHtml(item)}</span>`).join('')}</div>` : ''}
      ${connected.length ? `<ul class="setting-mini-relations">${connected.slice(0, 3).map(relation => `<li>${escapeHtml(relation.subject_name)} → ${escapeHtml(relation.predicate_label || predicateLabel(relation.predicate))} → ${escapeHtml(relation.object_name)}</li>`).join('')}</ul>` : ''}
    </article>
  `;
}

function renderSettingRelationCard(relation) {
  const intensity = relation.intensity !== null && relation.intensity !== undefined ? `강도 ${relation.intensity}` : '';
  const meta = [relation.visibility_label || relation.visibility || '범위 미정', spanLabel(relation.span), intensity].filter(Boolean);
  return `
    <article class="setting-relation-card setting-relationship-row">
      <div class="setting-relation-sentence">
        <strong>${escapeHtml(relation.subject_name)}</strong>
        <span>${escapeHtml(relation.predicate_label || predicateLabel(relation.predicate))}</span>
        <strong>${escapeHtml(relation.object_name)}</strong>
      </div>
      <p class="muted">${escapeHtml(meta.join(' · '))}</p>
    </article>
  `;
}

function renderSettingEventCard(event, scenes) {
  const linkedStoryItems = scenes.filter(scene => (event.consequence_ids || []).includes(`scene:${scene.id}`));
  const participants = event.participant_names?.length ? event.participant_names.join(' · ') : '등장 인물 미정';
  return `
    <article class="setting-event-card setting-event-row">
      <div class="setting-card-topline">
        <span class="badge">${event.chapter}장 사건</span>
        <span class="muted">${escapeHtml(event.location_name || '장소 미정')}</span>
      </div>
      <h4>${escapeHtml(event.name)}</h4>
      <p><strong>${escapeHtml(participants)}</strong> 사이에서 발생</p>
      ${linkedStoryItems.length ? `<p class="muted">이어지는 장면: ${linkedStoryItems.map(scene => `${scene.chapter}장 ${scene.goal}`).map(escapeHtml).join(' · ')}</p>` : ''}
    </article>
  `;
}

function renderSettingKnowledgeCard(fact) {
  return `
    <article class="setting-knowledge-card setting-list-row">
      <div class="setting-card-topline">
        <span class="badge">${escapeHtml(fact.knower_name || displayNameForEntity(fact.knower_id))}</span>
        <span class="muted">확신도 ${fact.certainty ?? '-'}</span>
      </div>
      <div class="setting-row-main">
        <h4>${escapeHtml(fact.fact)}</h4>
        <p class="muted">출처: ${escapeHtml(sourceLabel(fact.source || '미상'))} · ${escapeHtml(spanLabel(fact.span))}</p>
      </div>
    </article>
  `;
}

function renderSettingSceneCard(scene, writings) {
  const writing = writings.find(item => item.scene_id === scene.id || item.chapter === scene.chapter);
  const participants = scene.participant_names?.length ? scene.participant_names.join(' · ') : '등장 인물 미정';
  return `
    <article class="setting-scene-card setting-event-row">
      <div class="setting-card-topline">
        <span class="badge">${scene.chapter}장${writing ? ` · ${writing.episode}화` : ''}</span>
        <span class="muted">${escapeHtml(scene.location_name || '장소 미정')}</span>
      </div>
      <h4>${escapeHtml(scene.goal)}</h4>
      <p><strong>${escapeHtml(participants)}</strong> · ${escapeHtml(scene.conflict || '')}</p>
      <p class="muted">시점 ${escapeHtml(scene.pov_name || '미정')}</p>
      ${scene.validation_issues?.length ? `<span class="warning-pill">검증 이슈 ${scene.validation_issues.length}</span>` : ''}
    </article>
  `;
}

function spanLabel(span) {
  if (!span) return '전체 구간';
  const start = span.start_chapter;
  const end = span.end_chapter;
  if ((start === null || start === undefined) && (end === null || end === undefined)) return '전체 구간';
  if (start !== null && start !== undefined && (end === null || end === undefined)) return `${start}장부터`;
  if ((start === null || start === undefined) && end !== null && end !== undefined) return `${end}장까지`;
  return `${start}~${end}장`;
}

function renderOntologyCandidates(candidates) {
  const node = document.getElementById('ontology-candidates');
  if (!node) return;
  if (!candidates.length) {
    node.innerHTML = '<div class="card ghost-card">아직 검토할 설정 업데이트 후보가 없습니다.</div>';
    return;
  }
  node.innerHTML = candidates.map(candidate => `
    <article class="candidate-card ${escapeHtml(candidate.status)}">
      <div>
        <span class="status-pill">${candidateStatusLabel(candidate.status)}</span>
        <h3>${escapeHtml(candidate.target_type)} · ${escapeHtml(candidate.target_name)}</h3>
        <p>${escapeHtml(candidate.description || '설명이 없습니다.')}</p>
        <p class="muted">${escapeHtml(candidate.title || '')} · ${candidate.episode || '-'}화 · ${escapeHtml(candidate.change_type || '변화')}</p>
      </div>
      <div class="candidate-actions">
        <button type="button" data-candidate-action="approve" data-candidate-id="${escapeHtml(candidate.id)}">승인</button>
        <button class="secondary-button" type="button" data-candidate-action="reject" data-candidate-id="${escapeHtml(candidate.id)}">반려</button>
      </div>
    </article>
  `).join('');
  node.querySelectorAll('[data-candidate-action]').forEach(button => {
    button.addEventListener('click', () => decideOntologyCandidate(button.dataset.candidateId, button.dataset.candidateAction));
  });
}

function candidateStatusLabel(status) {
  if (status === 'approved') return '승인됨';
  if (status === 'rejected') return '반려됨';
  return '검토 대기';
}

async function reopenOntologyCandidate(candidateId) {
  try {
    await postJson(`/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/ontology-candidates/${encodeURIComponent(candidateId)}`, { status: 'pending' }, 'PUT');
  } catch (error) {
    alert(`승인을 취소하지 못했어요: ${errorText(error)}`);
    return;
  }
  await loadWorkspace(activeWorkspaceId);
}

async function decideOntologyCandidate(candidateId, action) {
  const status = action === 'approve' ? 'approved' : 'rejected';
  try {
    await postJson(`/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/ontology-candidates/${encodeURIComponent(candidateId)}`, { status }, 'PUT');
  } catch (error) {
    alert(`후보를 처리하지 못했어요: ${errorText(error)}`);
    return;
  }
  await loadWorkspace(activeWorkspaceId);
}

function renderGraph(graph) {
  const allNodes = graph?.nodes || [];
  const allEdges = graph?.edges || [];
  if (!allNodes.length) {
    document.getElementById('graph').innerHTML = '<div class="card">표시할 노드가 없습니다.</div>';
    return;
  }

  if (graphViewState.chapter === null || graphViewState.chapter === undefined) {
    graphViewState.chapter = graph.timeline?.default_chapter ?? 0;
  }
  const selectedChapter = Number(graphViewState.chapter);
  const filters = graphViewState.filters?.size ? graphViewState.filters : new Set((graph.filters || []).map(item => item.id));
  const visibleNodes = allNodes.filter(node => filters.has(node.type));
  const visibleNodeIds = new Set(visibleNodes.map(node => node.id));
  const visibleEdges = allEdges.filter(edge => visibleNodeIds.has(edge.subject_id) && visibleNodeIds.has(edge.object_id));
  const selectedId = visibleNodes.some(node => node.id === window.selectedGraphNodeId) ? window.selectedGraphNodeId : visibleNodes[0]?.id;
  window.selectedGraphNodeId = selectedId;
  const selectedNode = visibleNodes.find(node => node.id === selectedId) || visibleNodes[0] || allNodes[0];
  const nodeById = Object.fromEntries(visibleNodes.map(node => [node.id, node]));

  document.getElementById('graph').innerHTML = `
    <div class="graph-controls" aria-label="그래프 필터">
      <div>
        <div class="control-title">그래프 필터</div>
        <div class="filter-row">
          ${(graph.filters || []).map(filter => `
            <label class="filter-pill ${filters.has(filter.id) ? 'active' : ''}">
              <input type="checkbox" data-graph-filter="${escapeHtml(filter.id)}" ${filters.has(filter.id) ? 'checked' : ''} />
              ${escapeHtml(filter.label)}
            </label>
          `).join('')}
        </div>
      </div>
      <div class="timeline-control">
        <div class="control-title">작품 시간축 <strong>${selectedChapter}장</strong>${selectedWritingLabel(selectedChapter)}</div>
        <input id="graph-chapter-range" type="range" min="${graph.timeline?.min_chapter ?? 0}" max="${graph.timeline?.max_chapter ?? 0}" step="1" value="${selectedChapter}" aria-label="시간축" />
        <div class="timeline-scale">
          ${(graph.timeline?.chapters || []).map(chapter => `<button type="button" data-chapter-jump="${chapter}" class="${chapter === selectedChapter ? 'active' : ''}">${chapter}장</button>`).join('')}
        </div>
      </div>
    </div>
    <div class="graph-shell">
      <div class="graph-canvas-scroll">
        <div class="graph-canvas" aria-label="그래프 캔버스">
          <svg class="graph-svg" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            ${visibleEdges.map(edge => renderGraphLine(edge, nodeById, selectedId, selectedChapter)).join('')}
          </svg>
          ${visibleEdges.map(edge => renderGraphEdgeLabel(edge, nodeById, selectedId, selectedChapter)).join('')}
          ${visibleNodes.map(node => renderGraphNode(node, selectedId, selectedChapter)).join('')}
        </div>
      </div>
      <aside id="graph-detail" class="graph-detail" aria-label="노드 상세">
        ${renderGraphDetail(selectedNode, selectedChapter, visibleEdges)}
      </aside>
    </div>
  `;

  document.getElementById('graph').querySelectorAll('[data-graph-filter]').forEach(input => {
    input.addEventListener('change', event => {
      const value = event.target.dataset.graphFilter;
      if (event.target.checked) graphViewState.filters.add(value);
      else graphViewState.filters.delete(value);
      renderGraph(workspacePayload.graph);
    });
  });
  const range = document.getElementById('graph-chapter-range');
  if (range) {
    range.addEventListener('input', event => {
      graphViewState.chapter = Number(event.target.value);
      renderGraph(workspacePayload.graph);
    });
  }
  document.getElementById('graph').querySelectorAll('[data-chapter-jump]').forEach(button => {
    button.addEventListener('click', () => {
      graphViewState.chapter = Number(button.dataset.chapterJump);
      renderGraph(workspacePayload.graph);
    });
  });
  document.getElementById('graph').querySelectorAll('.graph-node').forEach(button => {
    button.addEventListener('pointerdown', () => selectGraphNode(button.dataset.nodeId));
    button.addEventListener('click', () => selectGraphNode(button.dataset.nodeId));
  });
}

function renderGraphLine(edge, nodeById, selectedId, selectedChapter) {
  const source = nodeById[edge.subject_id];
  const target = nodeById[edge.object_id];
  if (!source || !target) return '';
  const related = edge.subject_id === selectedId || edge.object_id === selectedId ? 'related' : '';
  const inactive = spanContains(edge.span, selectedChapter) ? '' : 'inactive';
  const knowledge = edge.kind === 'knowledge' ? 'knowledge-link' : '';
  return `<line class="${related} ${inactive} ${knowledge}" x1="${source.x}" y1="${source.y}" x2="${target.x}" y2="${target.y}" />`;
}

function renderGraphNode(node, selectedId, selectedChapter) {
  const active = spanContains(node.span, selectedChapter);
  const displayName = formatGraphNodeName(node.name);
  return `
    <button class="graph-node node-${escapeHtml(node.type)} ${node.id === selectedId ? 'active' : ''} ${active ? 'valid-now' : 'inactive'}" style="left:${node.x}%; top:${node.y}%" data-node-id="${escapeHtml(node.id)}" type="button" aria-label="${escapeHtml(node.name)} 상세 보기" title="${escapeHtml(node.name)}">
      <span class="node-orb"></span>
      <strong class="graph-node-title">${escapeHtml(displayName)}</strong>
      <small class="graph-node-meta">${escapeHtml(node.type_label)} · 연결 ${node.degree} · ${escapeHtml(node.span_label || '전체')}</small>
    </button>
  `;
}

function formatGraphNodeName(name = '') {
  const text = String(name || '').trim();
  return text.length > 18 ? `${text.slice(0, 18)}…` : text;
}

function renderGraphEdgeLabel(edge, nodeById, selectedId, selectedChapter) {
  const source = nodeById[edge.subject_id];
  const target = nodeById[edge.object_id];
  if (!source || !target) return '';
  const labelPosition = graphEdgeLabelPosition(source, target);
  const related = edge.subject_id === selectedId || edge.object_id === selectedId ? 'related' : '';
  const inactive = spanContains(edge.span, selectedChapter) ? '' : 'inactive';
  const label = edge.label || edge.predicate_label || predicateLabel(edge.predicate);
  return `<div class="graph-edge-label ${related} ${inactive}" data-edge-label="${escapeHtml(label)}" style="left:${labelPosition.left}%; top:${labelPosition.top}%">${escapeHtml(label)}</div>`;
}

function graphEdgeLabelPosition(source, target) {
  const midX = (source.x + target.x) / 2;
  const midY = (source.y + target.y) / 2;
  const dx = target.x - source.x;
  const dy = target.y - source.y;
  const length = Math.hypot(dx, dy) || 1;
  const offset = 4;
  return {
    left: clamp(midX + (-dy / length) * offset, 8, 92),
    top: clamp(midY + (dx / length) * offset, 8, 92),
  };
}

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value));
}

function spanContains(span, chapter) {
  if (!span) return true;
  const start = span.start_chapter;
  const end = span.end_chapter;
  if (start !== null && start !== undefined && chapter < start) return false;
  if (end !== null && end !== undefined && chapter > end) return false;
  return true;
}

function selectGraphNode(nodeId) {
  window.selectedGraphNodeId = nodeId;
  renderGraph(workspacePayload.graph);
}

function renderGraphDetail(node, selectedChapter, visibleEdges) {
  const entity = (workspacePayload?.entities || []).find(item => item.id === node.id) || node;
  const relations = visibleEdges.filter(edge => edge.subject_id === node.id || edge.object_id === node.id);
  const writings = (workspacePayload?.writings || []).filter(writing => writing.impact?.referenced_entities?.some(item => item.entity_id === node.id) || writing.impact?.knowledge_changes?.some(item => item.fact_id === node.id));
  const validNow = spanContains(node.span, selectedChapter);
  return `
    <div class="detail-kicker">노드 상세 · ${selectedChapter}장</div>
    <h3>${escapeHtml(entity.name)}</h3>
    <div class="detail-badges">
      <span class="badge">${escapeHtml(entity.type_label || node.type_label)}</span>
      <span class="validity-badge ${validNow ? 'on' : 'off'}">${validNow ? '현재 유효' : '아직/더 이상 비유효'}</span>
    </div>
    <p>${escapeHtml(entity.summary || '')}</p>
    <p class="muted">유효 구간: ${escapeHtml(entity.span_label || node.span_label || '전체')}</p>
    ${entity.certainty !== undefined ? `<p class="muted">확신도: ${entity.certainty}</p>` : ''}
    ${entity.source ? `<p class="muted">출처: ${escapeHtml(entity.source)}</p>` : ''}
    ${entity.desires?.length ? `<p class="muted">욕망: ${entity.desires.map(escapeHtml).join(', ')}</p>` : ''}
    ${entity.fears?.length ? `<p class="muted">두려움: ${entity.fears.map(escapeHtml).join(', ')}</p>` : ''}
    ${entity.secrets?.length ? `<p class="muted">비밀: ${entity.secrets.map(escapeHtml).join(', ')}</p>` : ''}
    ${entity.ideology ? `<p class="muted">이념: ${escapeHtml(entity.ideology)}</p>` : ''}
    ${entity.region ? `<p class="muted">지역: ${escapeHtml(entity.region)}</p>` : ''}
    <div class="detail-section">
      <strong>관련 연결</strong>
      ${relations.length ? `<ul>${relations.map(edge => `<li class="${spanContains(edge.span, selectedChapter) ? '' : 'muted'}">${escapeHtml(edge.subject_name)} → ${escapeHtml(edge.label || predicateLabel(edge.predicate))} → ${escapeHtml(edge.object_name)} <small>(${escapeHtml(edge.span_label || '전체')})</small></li>`).join('')}</ul>` : '<p class="muted">표시 중인 연결 없음</p>'}
    </div>
    <div class="detail-section">
      <strong>등장한 화</strong>
      ${writings.length ? `<ul>${writings.map(writing => `<li>${writing.episode}화 · ${escapeHtml(writing.title.replace(/^\d+화 · /, ''))}</li>`).join('')}</ul>` : '<p class="muted">아직 화별 원고에 직접 등장하지 않음</p>'}
    </div>
  `;
}

function renderEntityCards(entities) {
  document.getElementById('entities').innerHTML = entities.map(entity => `
    <div class="card compact-card">
      <span class="badge">${escapeHtml(entity.type_label || entity.entity_type)}</span>
      <h3>${escapeHtml(entity.name)}</h3>
      <p>${escapeHtml(entity.summary)}</p>
      ${entity.desires?.length ? `<p class="muted">욕망: ${entity.desires.map(escapeHtml).join(', ')}</p>` : ''}
      ${entity.fears?.length ? `<p class="muted">두려움: ${entity.fears.map(escapeHtml).join(', ')}</p>` : ''}
      ${entity.secrets?.length ? `<p class="muted">비밀: ${entity.secrets.map(escapeHtml).join(', ')}</p>` : ''}
      ${entity.ideology ? `<p class="muted">이념: ${escapeHtml(entity.ideology)}</p>` : ''}
      ${entity.region ? `<p class="muted">지역: ${escapeHtml(entity.region)}</p>` : ''}
    </div>
  `).join('');
}

function predicateLabel(predicate) {
  const labels = {
    member_of: '소속',
    distrusts: '불신',
    protects: '보호',
    investigates: '조사',
    opposes: '대립',
    knows: '인지',
    allied_with: '동맹',
    controls: '통제',
    trusts: '신뢰',
  };
  return labels[predicate] || predicate;
}

function renderRelations(relations) {
  document.getElementById('relations').innerHTML = relations.map(relation => `
    <div class="card compact-card">
      <h4>${escapeHtml(relation.subject_name)} → ${escapeHtml(predicateLabel(relation.predicate))} → ${escapeHtml(relation.object_name)}</h4>
      <p class="muted">공개 범위: ${escapeHtml(relation.visibility_label)}</p>
      <p class="muted">작품 시간축: ${relation.span.start_chapter ?? '처음'}장 ~ ${relation.span.end_chapter ?? '계속'}장</p>
      ${relation.intensity !== null && relation.intensity !== undefined ? `<p class="muted">강도: ${relation.intensity}</p>` : ''}
    </div>
  `).join('');
}

function displayNameForEntity(entityId) {
  const entity = (workspacePayload?.entities || []).find(item => item.id === entityId);
  if (entity) return entity.name;
  const labels = {
    char_narrator: '전지적 서술',
  };
  return labels[entityId] || '미정';
}

function sourceLabel(source) {
  const labels = {
    anonymous_letter: '익명 편지',
    omniscient_narration: '전지적 서술',
    system_log: '시스템 기록',
    sensor_log: '센서 기록',
  };
  return labels[source] || source;
}

function renderKnowledge(facts) {
  document.getElementById('knowledge').innerHTML = facts.map(fact => `
    <div class="card compact-card">
      <span class="badge">${escapeHtml(displayNameForEntity(fact.knower_id))}</span>
      <h4>${escapeHtml(fact.fact)}</h4>
      <p class="muted">확신도: ${fact.certainty}</p>
      <p class="muted">출처: ${escapeHtml(sourceLabel(fact.source || '미상'))}</p>
      <p class="muted">작품 시간축: ${fact.span.start_chapter ?? '처음'}장 ~ ${fact.span.end_chapter ?? '계속'}장</p>
    </div>
  `).join('');
}

function renderSceneCards(scenes) {
  const target = document.getElementById('assistant-scenes');
  if (!target) return;
  const sceneList = scenes || [];
  const writing = (workspacePayload?.writings || []).find(item => item.id === selectedWritingId);
  const linked = sceneList.filter(scene => scene.id === writing?.scene_id);
  const others = sceneList.filter(scene => scene.id !== writing?.scene_id);
  const linkedMarkup = linked.length
    ? linked.map(renderSceneCard).join('')
    : '<p class="muted">이 화에 연결된 장면이 없습니다.</p>';
  const othersMarkup = others.length
    ? `<details class="assistant-scene-toggle"><summary>다른 장면 ${others.length}개 보기</summary><div class="stack compact-assistant-stack">${others.map(renderSceneCard).join('')}</div></details>`
    : '';
  target.innerHTML = sceneList.length ? linkedMarkup + othersMarkup : '<p class="muted">등록된 장면이 없습니다.</p>';
}

function renderSceneCard(scene) {
  return `
    <div class="compact-card assistant-mini-card">
      <span class="badge">${scene.chapter}장</span>
      <h3>${escapeHtml(scene.goal)}</h3>
      <p class="muted">갈등: ${escapeHtml(scene.conflict)}</p>
      <p class="muted">시점: ${escapeHtml(scene.pov_name)}</p>
      <p class="muted">장소: ${escapeHtml(scene.location_name || '미정')}</p>
      <p class="muted">등장: ${scene.participant_names.map(escapeHtml).join(', ')}</p>
      <p class="muted">검증 이슈: ${scene.validation_issues?.length || 0}</p>
    </div>
  `;
}

function sceneDisplayName(sceneId) {
  const scene = (workspacePayload?.scenes || []).find(item => item.id === sceneId);
  if (!scene) return '미정';
  return `${scene.chapter}장 · ${scene.goal}`;
}

function renderIssues(issues) {
  const target = document.getElementById('assistant-issues');
  if (!target) return;
  if (!issues?.length) {
    target.innerHTML = '<div class="assistant-mini-card success-border">현재 감지된 검증 이슈가 없습니다.</div>';
    return;
  }
  target.innerHTML = issues.map(issue => `
    <div class="issue compact-card assistant-mini-card">
      <h4>${escapeHtml(issue.label || issue.code)}</h4>
      <p class="muted">장면: ${escapeHtml(sceneDisplayName(issue.scene_id))}</p>
      <p class="muted">대상: ${escapeHtml(issue.entity_name || issue.entity_id)}</p>
      ${issue.fact ? `<p>관련 사실: ${escapeHtml(issue.fact)}</p>` : ''}
    </div>
  `).join('');
}

function renderWritings(writings) {
  const node = document.getElementById('writings');
  if (!writings?.length) {
    node.innerHTML = '<div class="card">아직 등록된 화별 원고가 없습니다.</div>';
    renderWritingAssistant(null);
    return;
  }
  const sorted = [...writings].sort((a, b) => (a.episode || a.chapter || 0) - (b.episode || b.chapter || 0));
  const selected = sorted.find(writing => writing.id === selectedWritingId) || sorted[0];
  selectedWritingId = selected.id;
  pendingAiEdits.forEach((pending, writingId) => {
    const writing = sorted.find(item => item.id === writingId);
    if (!writing || Number(writing.revision) !== Number(pending.data.base_revision)) pendingAiEdits.delete(writingId);
  });
  const unsavedDraft = dirtyWritingId === selected.id ? {
    title: document.getElementById(`writing-title-${selected.id}`)?.value,
    body: document.getElementById(`writing-body-${selected.id}`)?.value,
  } : null;
  node.innerHTML = `
    <div class="episode-board writing-fill-stage">
      <div class="episode-list single-episode">
        ${renderEpisodeCard(selected)}
      </div>
    </div>
  `;
  renderWritingAssistant(selected);
  bindWritingActionHandlers(document);
  const titleNode = document.getElementById(`writing-title-${selected.id}`);
  const bodyNode = document.getElementById(`writing-body-${selected.id}`);
  if (unsavedDraft?.body !== undefined) {
    titleNode.value = unsavedDraft.title;
    bodyNode.value = unsavedDraft.body;
    markWritingDirty(selected.id);
  }
  [titleNode, bodyNode].forEach(input => input?.addEventListener('input', () => markWritingDirty(selected.id)));
}

function bindWritingActionHandlers(root) {
  root.querySelectorAll('[data-save-writing-id]').forEach(button => {
    button.addEventListener('click', () => saveWritingDraft(button.dataset.saveWritingId));
  });
  root.querySelectorAll('[data-delete-writing-id]').forEach(button => {
    button.addEventListener('click', () => handleDeleteWriting(button.dataset.deleteWritingId));
  });
  root.querySelectorAll('[data-paragraph-edit-id]').forEach(button => {
    button.addEventListener('click', () => handleParagraphEdit(button.dataset.paragraphEditId, false));
  });
  root.querySelectorAll('[data-paragraph-apply-id]').forEach(button => {
    button.addEventListener('click', () => handleParagraphEdit(button.dataset.paragraphApplyId, true));
  });
  root.querySelectorAll('[data-paragraph-cancel-id]').forEach(button => {
    button.addEventListener('click', () => {
      const writingId = button.dataset.paragraphCancelId;
      pendingAiEdits.delete(writingId);
      const applyButton = document.querySelector(`[data-paragraph-apply-id="${CSS.escape(writingId)}"]`);
      if (applyButton) applyButton.disabled = true;
      const resultNode = document.getElementById(`paragraph-edit-result-${writingId}`);
      if (resultNode) resultNode.textContent = '취소했습니다. 원고에는 반영하지 않았습니다.';
    });
  });
  root.querySelectorAll('[data-ontology-extract-id]').forEach(button => {
    button.addEventListener('click', () => handleWritingOntologyExtract(button.dataset.ontologyExtractId));
  });
  root.querySelectorAll('[data-restore-writing-id]').forEach(button => {
    button.addEventListener('click', () => restoreWritingVersion(button.dataset.restoreWritingId, Number(button.dataset.restoreRevision)));
  });
  root.querySelectorAll('[data-consistency-check-id]').forEach(button => {
    button.addEventListener('click', () => handleWritingConsistencyCheck(button.dataset.consistencyCheckId));
  });
}

function restoreWritingVersion(writingId, revision) {
  const writing = (workspacePayload?.writings || []).find(item => item.id === writingId);
  const version = writing?.versions?.find(item => Number(item.revision) === revision);
  const titleNode = document.getElementById(`writing-title-${writingId}`);
  const bodyNode = document.getElementById(`writing-body-${writingId}`);
  if (!version || !titleNode || !bodyNode) return;
  titleNode.value = version.title || titleNode.value;
  bodyNode.value = version.body || '';
  markWritingDirty(writingId);
  const statusNode = document.getElementById(`writing-save-status-${writingId}`);
  if (statusNode) statusNode.textContent = `버전 ${revision} 내용을 불러왔어요 · 저장하면 반영돼요`;
  bodyNode.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function paragraphOptions(body) {
  const paragraphs = String(body || '').split(/\n\s*\n/).filter(part => part.trim());
  const count = Math.max(1, paragraphs.length);
  return Array.from({ length: count }, (_, index) => `<option value="${index}">${index + 1}번 문단</option>`).join('');
}

async function handleParagraphEdit(writingId, apply) {
  const instructionNode = document.getElementById(`paragraph-instruction-${writingId}`);
  let resultNode = document.getElementById(`paragraph-edit-result-${writingId}`);
  let previewButton = document.querySelector(`[data-paragraph-edit-id="${CSS.escape(writingId)}"]`);
  let applyButton = document.querySelector(`[data-paragraph-apply-id="${CSS.escape(writingId)}"]`);
  const pending = pendingAiEdits.get(writingId);
  if (apply && !pending) {
    if (resultNode) resultNode.textContent = '먼저 "AI 수정 미리보기"로 변경안을 확인해 주세요.';
    return;
  }
  const instruction = apply ? pending.instruction : instructionNode?.value?.trim();
  if (!instruction) {
    if (resultNode) resultNode.textContent = '수정 지시를 입력해 주세요.';
    instructionNode?.focus();
    return;
  }
  if (!(await saveIfDirty())) return;
  // Saving re-renders the assistant panel, so look the nodes up again.
  resultNode = document.getElementById(`paragraph-edit-result-${writingId}`);
  previewButton = document.querySelector(`[data-paragraph-edit-id="${CSS.escape(writingId)}"]`);
  applyButton = document.querySelector(`[data-paragraph-apply-id="${CSS.escape(writingId)}"]`);
  if (resultNode) resultNode.innerHTML = apply ? '변경안을 원고에 저장하는 중입니다…' : 'AI가 원고 전체와 현재 설정을 읽고 고쳐 쓰는 중입니다…';
  [previewButton, applyButton].forEach(button => { if (button) button.disabled = true; });
  try {
    const body = apply
      ? { instruction, apply: true, base_revision: pending.data.base_revision, revised_body: pending.data.revised_body, ontology_update_candidates: pending.data.ontology_update_candidates || [] }
      : { instruction, apply: false, model: document.getElementById('ontology-agent-model')?.value || undefined };
    const data = await postJson(`/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/writings/${encodeURIComponent(writingId)}/ai-edit`, body);
    if (apply) {
      pendingAiEdits.delete(writingId);
      selectedWritingId = writingId;
      await loadWorkspace(activeWorkspaceId);
      const refreshed = document.getElementById(`paragraph-edit-result-${writingId}`);
      if (refreshed) {
        refreshed.closest('details')?.setAttribute('open', '');
        refreshed.innerHTML = `<div class="paragraph-diff-card success-border"><strong>원고에 반영했어요 · 버전 ${data.writing.revision}</strong><p class="muted">이전 원고는 버전 기록에서 되돌릴 수 있어요.${data.ontology_update_candidates?.length ? ` 설정 후보 ${data.ontology_update_candidates.length}개를 설정/관계 탭에 추가했어요.` : ''}</p></div>`;
      }
    } else {
      pendingAiEdits.set(writingId, { instruction, data });
      if (resultNode) resultNode.innerHTML = renderParagraphEditResult(data, false);
    }
  } catch (error) {
    if (resultNode) resultNode.innerHTML = `<div class="card issue">AI 수정 실패: ${escapeHtml(errorText(error))}</div>`;
  } finally {
    const refreshedPreview = document.querySelector(`[data-paragraph-edit-id="${CSS.escape(writingId)}"]`);
    const refreshedApply = document.querySelector(`[data-paragraph-apply-id="${CSS.escape(writingId)}"]`);
    if (refreshedPreview) refreshedPreview.disabled = false;
    if (refreshedApply) refreshedApply.disabled = !pendingAiEdits.has(writingId);
  }
}

function renderParagraphEditResult(data, applied) {
  const workflow = data.workflow || ['현재 설정 기반 흐름 구성', '원고 작성', '설정 변화 확인'];
  const candidates = data.ontology_update_candidates || [];
  return `
    <div class="paragraph-diff-card">
      <strong>${applied ? '적용 완료' : 'AI 수정 미리보기 · 마음에 들면 "적용"을 누르세요'}</strong>
      <div class="sequence-strip compact-sequence">${workflow.map(step => `<span>${escapeHtml(step)}</span>`).join('')}</div>
      <div class="paragraph-diff-grid">
        <pre><b>수정 전</b>\n${escapeHtml(data.diff?.before || data.original_body || '')}</pre>
        <pre><b>수정 후</b>\n${escapeHtml(data.diff?.after || data.revised_body || '')}</pre>
      </div>
      <div class="list-block"><strong>설정 변화 확인</strong>${candidates.length ? `<ul>${candidates.map(candidate => `<li>${escapeHtml(candidate.target_type)} · ${escapeHtml(candidate.target_name)} — ${escapeHtml(candidate.description || '')}</li>`).join('')}</ul>` : '<p class="muted">추가 후보 없음</p>'}</div>
      <div class="list-block"><strong>충돌 검사</strong>${data.conflict_issues?.length ? `<ul>${data.conflict_issues.map(issue => `<li>${escapeHtml(issue.label || '검사')} · ${escapeHtml(issue.detail || '')}</li>`).join('')}</ul>` : '<p class="muted">충돌 이슈 없음</p>'}</div>
    </div>
  `;
}

async function handleWritingOntologyExtract(writingId) {
  if (!(await saveIfDirty())) return;
  const instructionNode = document.getElementById(`ontology-extract-instruction-${writingId}`);
  const resultNode = document.getElementById(`ontology-extract-result-${writingId}`);
  const button = document.querySelector(`[data-ontology-extract-id="${CSS.escape(writingId)}"]`);
  const instruction = instructionNode?.value?.trim() || '이 화 원고에서 신규/변경/충돌 설정 후보를 추출';
  if (resultNode) resultNode.innerHTML = '회차 원고와 기존 설정을 비교해 후보를 분리 중입니다…';
  if (button) {
    button.disabled = true;
    button.textContent = '설정 감지 중…';
  }
  try {
    const data = await postJson(`/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/writings/${encodeURIComponent(writingId)}/ontology-extract`, { instruction, model: document.getElementById('ontology-agent-model')?.value || undefined });
    if (data.extracted_candidates?.length) {
      const byId = new Map((workspacePayload.ontology_candidates || []).map(candidate => [candidate.id, candidate]));
      data.extracted_candidates.forEach(candidate => byId.set(candidate.id, candidate));
      workspacePayload.ontology_candidates = Array.from(byId.values());
      renderOntologyCandidates(workspacePayload.ontology_candidates);
    }
    if (resultNode) resultNode.innerHTML = renderWritingOntologyExtractResult(data);
  } catch (error) {
    if (resultNode) resultNode.innerHTML = `<div class="card issue">설정 변화 감지 실패: ${escapeHtml(errorText(error))}</div>`;
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = '설정 변화 감지';
    }
  }
}

function renderWritingOntologyExtractResult(data) {
  const candidates = data.extracted_candidates || [];
  const conflicts = data.conflicts || [];
  return `
    <div class="paragraph-diff-card success-border">
      <strong>설정 변화 감지 결과</strong>
      <p>${escapeHtml(data.answer || '회차 원고 분석을 완료했습니다.')}</p>
      <div class="sequence-strip compact-sequence">${(data.workflow || []).map(step => `<span>${escapeHtml(step)}</span>`).join('')}</div>
      <div class="list-block"><strong>추출된 회차 후보</strong>${candidates.length ? `<ul>${candidates.map(candidate => `<li>${escapeHtml(candidate.target_type)} · ${escapeHtml(candidate.target_name)} — ${escapeHtml(candidate.description || '')}</li>`).join('')}</ul>` : '<p class="muted">추출 후보 없음</p>'}</div>
      <div class="list-block"><strong>충돌/확인 필요</strong>${conflicts.length ? `<ul>${conflicts.map(conflict => `<li>${escapeHtml(conflict.level || '검토')} · ${escapeHtml(conflict.summary || conflict.detail || '')}</li>`).join('')}</ul>` : '<p class="muted">감지된 충돌 없음</p>'}</div>
    </div>
  `;
}

async function handleWritingConsistencyCheck(writingId) {
  if (!(await saveIfDirty())) return;
  const resultNode = document.getElementById(`consistency-check-result-${writingId}`);
  const button = document.querySelector(`[data-consistency-check-id="${CSS.escape(writingId)}"]`);
  if (resultNode) resultNode.innerHTML = '장면 연결, 시간 흐름, 설정 후보 상태를 점검 중입니다…';
  if (button) {
    button.disabled = true;
    button.textContent = '점검 중…';
  }
  try {
    const data = await fetchJson(`/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/writings/${encodeURIComponent(writingId)}/consistency-check`);
    if (resultNode) resultNode.innerHTML = renderWritingConsistencyResult(data);
  } catch (error) {
    if (resultNode) resultNode.innerHTML = `<div class="card issue">모순 검사 실패: ${escapeHtml(errorText(error))}</div>`;
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = '모순 검사 실행';
    }
  }
}

function renderWritingConsistencyResult(data) {
  const metrics = data.metrics || {};
  const checks = data.checks || [];
  const pending = data.pending_candidates || [];
  const actions = data.next_actions || [];
  return `
    <div class="paragraph-diff-card ${data.verdict?.status === 'ok' ? 'success-border' : 'issue-soft'}">
      <div class="workflow-head">
        <strong>모순 검사 결과</strong>
        <span class="status-pill ${data.verdict?.status === 'ok' ? 'ok' : 'error'}">${escapeHtml(data.verdict?.label || '점검')}</span>
      </div>
      <p>${escapeHtml(data.verdict?.detail || '')}</p>
      <div class="sequence-strip compact-sequence">
        <span>언급 설정 ${metrics.referenced_entities ?? 0}</span>
        <span>관계 변화 ${metrics.relation_changes ?? 0}</span>
        <span>지식 변화 ${metrics.knowledge_changes ?? 0}</span>
        <span>대기 후보 ${metrics.pending_candidates ?? pending.length}</span>
      </div>
      <div class="list-block"><strong>점검 항목</strong>${checks.length ? `<ul>${checks.map(item => `<li>${escapeHtml(item.status === 'ok' ? '정상' : '확인')} · ${escapeHtml(item.label || '')} — ${escapeHtml(item.detail || '')}</li>`).join('')}</ul>` : '<p class="muted">점검 항목 없음</p>'}</div>
      <div class="list-block"><strong>이 화의 대기 후보</strong>${pending.length ? `<ul>${pending.map(candidate => `<li>${escapeHtml(candidate.target_type)} · ${escapeHtml(candidate.target_name)} — ${escapeHtml(candidate.description || '')}</li>`).join('')}</ul>` : '<p class="muted">대기 후보 없음</p>'}</div>
      <div class="list-block"><strong>다음 작업</strong>${actions.length ? `<ul>${actions.map(action => `<li>${escapeHtml(action)}</li>`).join('')}</ul>` : '<p class="muted">바로 이어서 집필해도 좋습니다.</p>'}</div>
    </div>
  `;
}

async function saveWritingDraft(writingId, { changeNote = null } = {}) {
  const titleNode = document.getElementById(`writing-title-${writingId}`);
  const bodyNode = document.getElementById(`writing-body-${writingId}`);
  const noteNode = document.getElementById(`writing-note-${writingId}`);
  const statusNode = document.getElementById(`writing-save-status-${writingId}`);
  const button = document.querySelector(`[data-save-writing-id="${CSS.escape(writingId)}"]`);
  if (!titleNode || !bodyNode || !activeWorkspaceId) return false;
  const title = titleNode.value.trim();
  if (!title) {
    if (statusNode) statusNode.textContent = '저장 실패: 화 제목을 입력해 주세요.';
    titleNode.focus();
    return false;
  }
  const savedBody = bodyNode.value;
  const savedTitle = titleNode.value;
  const cursor = { start: bodyNode.selectionStart, end: bodyNode.selectionEnd, scroll: bodyNode.scrollTop, focused: document.activeElement === bodyNode };
  if (statusNode) statusNode.textContent = '저장 중...';
  if (button) button.disabled = true;
  try {
    const payload = await postJson(`/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/writings/${encodeURIComponent(writingId)}`, {
      title,
      body: savedBody,
      change_note: changeNote || noteNode?.value?.trim() || '사용자 원고 저장',
    }, 'PUT');
    workspacePayload.writings = (workspacePayload.writings || []).map(writing => writing.id === writingId ? payload.writing : writing);
    const editedSinceSave = bodyNode.value !== savedBody || titleNode.value !== savedTitle;
    if (dirtyWritingId === writingId && !editedSinceSave) dirtyWritingId = null;
    if (selectedWritingId === writingId) {
      renderWritings(workspacePayload.writings);
      renderExplorerWritingList(workspacePayload.writings);
      const refreshedBody = document.getElementById(`writing-body-${writingId}`);
      if (refreshedBody) {
        refreshedBody.scrollTop = cursor.scroll;
        if (cursor.focused) {
          refreshedBody.focus();
          refreshedBody.setSelectionRange(cursor.start, cursor.end);
        }
      }
    }
    renderSettingMap(workspacePayload);
    const refreshedStatus = document.getElementById(`writing-save-status-${writingId}`);
    if (refreshedStatus && dirtyWritingId !== writingId) refreshedStatus.textContent = `저장 완료 · 버전 ${payload.writing.revision}`;
    return true;
  } catch (error) {
    if (statusNode) statusNode.textContent = `저장 실패: ${errorText(error)}`;
    alert(`원고를 저장하지 못했어요: ${errorText(error)}`);
    return false;
  } finally {
    if (button) button.disabled = false;
  }
}

function syncGraphToWriting(writing) {
  if (!writing) return;
  graphViewState.chapter = Number(writing.chapter ?? writing.episode ?? graphViewState.chapter ?? 0);
}

function typewriterText(node, text, { speed = 12 } = {}) {
  if (!node) return Promise.resolve();
  const fullText = String(text || '');
  node.textContent = '';
  node.classList.add('streaming-text');
  return new Promise(resolve => {
    let index = 0;
    const writeNext = () => {
      const chunk = fullText.slice(index, index + 3);
      node.textContent += chunk;
      index += chunk.length;
      if (index >= fullText.length) {
        node.classList.remove('streaming-text');
        resolve();
        return;
      }
      window.setTimeout(writeNext, speed);
    };
    writeNext();
  });
}

function streamAgentProgress(container, steps, { title = 'Agent가 작업 중입니다' } = {}) {
  if (!container) return () => {};
  const card = document.createElement('div');
  card.className = 'card agent-progress-card';
  card.innerHTML = `
    <strong>${escapeHtml(title)}</strong>
    <p class="muted" data-agent-progress-text></p>
    <div class="agent-progress-dots" aria-hidden="true"><span></span><span></span><span></span></div>
  `;
  container.insertAdjacentElement('afterbegin', card);
  const textNode = card.querySelector('[data-agent-progress-text]');
  const progressSteps = steps?.length ? steps : ['요청을 정리하는 중입니다…', '작품 맥락을 읽는 중입니다…', '답변을 쓰는 중입니다…'];
  let index = 0;
  textNode.textContent = progressSteps[index];
  const timer = window.setInterval(() => {
    index = Math.min(index + 1, progressSteps.length - 1);
    textNode.textContent = progressSteps[index];
  }, 1100);
  return ({ remove = true, doneText = '완료되었습니다.' } = {}) => {
    window.clearInterval(timer);
    textNode.textContent = doneText;
    if (remove) card.remove();
  };
}

function renderNextEpisodeLoop(result = null, options = {}) {
  const node = document.getElementById('next-episode-loop');
  if (!node) return;
  const sorted = [...(workspacePayload?.writings || [])].sort((a, b) => (a.episode || a.chapter || 0) - (b.episode || b.chapter || 0));
  const current = sorted.find(item => item.id === selectedWritingId) || sorted[sorted.length - 1];
  const hooks = (workspacePayload?.story_hooks || [])
    .filter(hook => !['resolved', 'dropped'].includes(hook.status))
    .slice(0, 5)
    .map(hook => hook.title || hook.description)
    .filter(Boolean);
  node.innerHTML = `
    <div class="next-context-card card">
      <h3>현재 화 원고</h3>
      <p>${current ? escapeHtml(current.body).slice(0, 180) : '아직 선택한 원고가 없습니다.'}</p>
    </div>
    <div class="next-context-card card">
      <h3>미해결 설정 단서</h3>
      ${hooks.length ? `<ul>${hooks.map(hook => `<li>${escapeHtml(hook)}</li>`).join('')}</ul>` : '<p class="muted">등록된 설정 단서가 없습니다.</p>'}
    </div>
    <div class="next-context-card card">
      <h3>현재 설정 상태</h3>
      <p>설정 ${workspacePayload?.summary?.entity_count || 0}개 · 관계 ${workspacePayload?.summary?.relation_count || 0}개 · 지식 ${workspacePayload?.summary?.knowledge_count || 0}개 · 승인된 설정 ${workspacePayload?.approved_updates?.length || 0}개</p>
    </div>
    ${result ? renderNextEpisodeResult(result, options) : ''}
  `;
}

function renderNextEpisodeResult(result, { stream = false } = {}) {
  const context = result.loop_context || {};
  const writing = result.writing || {};
  const body = stream ? '' : escapeHtml(writing.body || '');
  return `
    <div class="next-result-card card success-border">
      <h3>현재 화 원고 저장 완료</h3>
      <p class="muted">${escapeHtml(context.previous_episode || '-')}화 맥락 · ${escapeHtml(context.tone || '')}</p>
      <h4>${escapeHtml(writing.title || '')}</h4>
      <pre data-stream-target="current-writing">${body}</pre>
      <div class="list-block"><strong>설정 초점</strong>${context.ontology_focus?.length ? `<ul>${context.ontology_focus.map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul>` : '<p class="muted">초점 없음</p>'}</div>
    </div>
  `;
}

async function handleNextEpisode(event) {
  event.preventDefault();
  const button = document.getElementById('next-episode-button');
  const resultNode = document.getElementById('next-episode-loop');
  const payload = {
    writing_id: selectedWritingId,
    episode_goal: document.getElementById('next-episode-goal').value.trim(),
    tone: document.getElementById('next-episode-tone').value.trim() || '장편 연재 톤',
  };
  if (!payload.episode_goal) {
    resultNode.insertAdjacentHTML('afterbegin', '<div class="card issue">이번 화 목표를 입력해 주세요.</div>');
    document.getElementById('next-episode-goal').focus();
    return;
  }
  if (!(await saveIfDirty())) return;
  button.disabled = true;
  button.textContent = '현재 화 작성 중…';
  const stopProgress = streamAgentProgress(resultNode, [
    '현재 화 원고와 설정 단서를 읽는 중입니다…',
    '이어질 장면의 목표와 톤을 맞추는 중입니다…',
    '원고를 작성하고 저장 준비 중입니다…',
  ], { title: '집필 Agent가 현재 화를 쓰고 있습니다' });
  try {
    const data = await postJson(`/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/writings/current-episode`, payload);
    selectedWritingId = data.writing.id;
    stopProgress();
    await loadWorkspace(activeWorkspaceId);
    renderNextEpisodeLoop(data, { stream: true });
    document.getElementById('writings-section')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    const statusNode = document.getElementById(`writing-save-status-${data.writing.id}`);
    if (statusNode) statusNode.textContent = `AI가 쓴 원고를 저장했어요 · 버전 ${data.writing.revision} (이전 원고는 버전 기록에 있어요)`;
    await typewriterText(document.querySelector('[data-stream-target="current-writing"]'), data.writing.body || '', { speed: 8 });
  } catch (error) {
    stopProgress();
    resultNode.insertAdjacentHTML('afterbegin', `<div class="card issue">현재 화 작성 실패: ${escapeHtml(errorText(error))}</div>`);
  } finally {
    button.disabled = false;
    button.textContent = '현재 화 이어쓰기';
  }
}

function selectedWritingLabel(chapter) {
  const writing = (workspacePayload?.writings || []).find(item => item.id === selectedWritingId);
  if (!writing) return '';
  const writingChapter = Number(writing.chapter ?? writing.episode ?? -1);
  if (writingChapter !== Number(chapter)) return '';
  return ` <span class="timeline-episode-chip">선택한 화 ${writing.episode ?? writing.chapter}화</span>`;
}

function renderEpisodeCard(writing) {
  const versions = writing.versions || [];
  return `
    <article class="episode-card writing-only-card">
      <div class="writing-editor-card">
        <label class="writing-title-line">
          <span class="visually-hidden">화 제목</span>
          <input id="writing-title-${escapeHtml(writing.id)}" value="${escapeHtml(writing.title)}" />
        </label>
        <label class="writing-body-line">
          <span class="visually-hidden">원고 편집</span>
          <textarea id="writing-body-${escapeHtml(writing.id)}" rows="22">${escapeHtml(writing.body)}</textarea>
        </label>
        <div class="writing-actions writing-save-line">
          <label class="writing-note-inline">
            <span class="visually-hidden">저장 메모</span>
            <input id="writing-note-${escapeHtml(writing.id)}" placeholder="저장 메모 (선택)" />
          </label>
          <button type="button" data-save-writing-id="${escapeHtml(writing.id)}">원고 저장</button>
          <span id="writing-save-status-${escapeHtml(writing.id)}" class="muted">버전 ${writing.revision || 1}</span>
        </div>
        <details class="version-history compact-version-history">
          <summary>버전 기록 · ${versions.length}개</summary>
          ${versions.length ? `<div class="version-list">${versions.map(version => renderWritingVersion(version, writing.id)).join('')}</div>` : '<p class="muted">아직 이전 버전이 없습니다.</p>'}
        </details>
        <div class="danger-line">
          <button type="button" class="danger-link" data-delete-writing-id="${escapeHtml(writing.id)}">이 화 삭제</button>
        </div>
      </div>
    </article>
  `;
}

function renderWritingAssistant(writing) {
  const target = document.getElementById('writing-assistant-tools');
  if (!target) return;
  if (!writing) {
    target.innerHTML = `
      <b>선택한 화 보조 도구</b>
    `;
    return;
  }
  // Keep the writer's open tools and typed instructions when the same episode re-renders (e.g. after a save).
  const sameWriting = target.querySelector('.assistant-selected-writing')?.dataset.assistantWritingId === writing.id;
  const openTools = sameWriting ? [...target.querySelectorAll('details')].map(details => details.open) : [];
  const typed = sameWriting ? [...target.querySelectorAll('textarea[id]')].map(node => [node.id, node.value]) : [];
  target.innerHTML = renderEpisodeSupportCard(writing);
  target.querySelectorAll('details').forEach((details, index) => { if (openTools[index]) details.open = true; });
  typed.forEach(([id, value]) => {
    const node = document.getElementById(id);
    if (node) node.value = value;
  });
}

function renderEpisodeSupportCard(writing) {
  const changes = writing.ontology_changes || [];
  return `
    <div class="assistant-selected-writing" data-assistant-writing-id="${escapeHtml(writing.id)}">
      <span class="selected-episode-label">${formatWritingFileName(writing)}</span>
      <h3>선택한 화 보조 도구</h3>
      <p class="muted">연결 장면: ${escapeHtml(sceneDisplayName(writing.scene_id))}</p>
      <div class="episode-metrics assistant-metrics">
        <span>설정 ${writing.impact?.referenced_entities?.length || 0}</span>
        <span>관계 ${writing.impact?.relation_changes?.length || 0}</span>
        <span>지식 ${writing.impact?.knowledge_changes?.length || 0}</span>
      </div>
      <details class="paragraph-editor-card assistant-tool-card assistant-tool-details">
        <summary>AI 수정</summary>
        <div class="tool-detail-body">
        <label>
          수정 지시
          <textarea id="paragraph-instruction-${escapeHtml(writing.id)}" rows="4" placeholder="예: 시온의 동요를 더 선명하게 하고, 새 설정 변화가 있으면 후보로 분리"></textarea>
        </label>
        <div class="sequence-strip compact-sequence">
          <span>현재 설정 기반 흐름 구성</span>
          <span>원고 작성</span>
          <span>설정 변화 확인</span>
        </div>
        <div class="writing-actions">
          <button type="button" data-paragraph-edit-id="${escapeHtml(writing.id)}">AI 수정 미리보기</button>
          <button type="button" class="secondary-button" data-paragraph-apply-id="${escapeHtml(writing.id)}" ${pendingAiEdits.has(writing.id) ? '' : 'disabled'}>적용</button>
          <button type="button" class="secondary-button" data-paragraph-cancel-id="${escapeHtml(writing.id)}">취소</button>
        </div>
        <div id="paragraph-edit-result-${escapeHtml(writing.id)}" class="paragraph-edit-result muted">수정 지시를 입력하면 원고 전체와 현재 설정을 기준으로 변경안을 만듭니다.</div>
        </div>
      </details>
      <details class="paragraph-editor-card assistant-tool-card assistant-tool-details">
        <summary>모순 검사</summary>
        <div class="tool-detail-body">
        <div class="writing-actions">
          <button type="button" data-consistency-check-id="${escapeHtml(writing.id)}">모순 검사 실행</button>
        </div>
        <div id="consistency-check-result-${escapeHtml(writing.id)}" class="paragraph-edit-result muted">원고 저장/설정 감지 전후에 누르면 현재 화의 흐름과 설정 충돌을 빠르게 확인합니다.</div>
        </div>
      </details>
      <details class="paragraph-editor-card assistant-tool-card assistant-tool-details">
        <summary>설정 변화 감지</summary>
        <div class="tool-detail-body">
        <label>
          감지 지시
          <textarea id="ontology-extract-instruction-${escapeHtml(writing.id)}" rows="3" placeholder="예: 신규 인물·관계·지식·상태 변화와 모순만 후보로 분리"></textarea>
        </label>
        <div class="sequence-strip compact-sequence">
          <span>회차 원고 읽기</span>
          <span>기존 설정과 비교</span>
          <span>승인할 후보만 분리</span>
        </div>
        <div class="writing-actions">
          <button type="button" data-ontology-extract-id="${escapeHtml(writing.id)}">설정 변화 감지</button>
        </div>
        <div id="ontology-extract-result-${escapeHtml(writing.id)}" class="paragraph-edit-result muted">원고 입력/수정 후 누르면 승인 가능한 설정 업데이트 후보로 분리합니다.</div>
        </div>
      </details>
      <details class="manuscript-preview assistant-tool-card assistant-tool-details">
        <summary>설정 하이라이트 미리보기</summary>
        <div class="tool-detail-body"><div class="prose-block manuscript">${highlightOntologyText(writing.body, writing.impact)}</div></div>
      </details>
      <details class="assistant-tool-card assistant-tool-details">
        <summary>이 화의 설정 변화</summary>
        <div class="tool-detail-body">
        ${changes.length ? `<div class="change-list">${changes.map(renderOntologyChange).join('')}</div>` : '<p class="muted">명시 변화 없음</p>'}
        ${renderImpact(writing.impact)}
        </div>
      </details>
    </div>
  `;
}

function renderWritingVersion(version, writingId) {
  return `
    <div class="version-item">
      <div class="version-item-head">
        <strong>버전 ${version.revision} · ${escapeHtml(version.change_note || '저장')}</strong>
        <button type="button" class="secondary-button" data-restore-writing-id="${escapeHtml(writingId)}" data-restore-revision="${escapeHtml(version.revision)}">이 버전 불러오기</button>
      </div>
      <p class="muted">${escapeHtml(version.saved_at || '')}</p>
      <p>${escapeHtml(version.title || '')}</p>
      <pre>${escapeHtml(version.body || '')}</pre>
    </div>
  `;
}

function renderOntologyChange(change) {
  const className = change.change_type === '삭제' ? 'delete' : change.change_type === '수정' ? 'modify' : 'add';
  return `
    <div class="change-item ${className}">
      <span>${escapeHtml(change.change_type)}</span>
      <strong>${escapeHtml(change.target_type)} · ${escapeHtml(change.target_name)}</strong>
      <p>${escapeHtml(change.description)}</p>
    </div>
  `;
}

function highlightOntologyText(value, impact) {
  let html = escapeHtml(value);
  const names = [...new Set((impact?.referenced_entities || []).map(item => item.name).filter(Boolean))]
    .sort((a, b) => b.length - a.length);
  names.forEach(name => {
    const escaped = escapeHtml(name);
    html = html.replaceAll(escaped, `<mark>${escaped}</mark>`);
  });
  (impact?.knowledge_changes || []).forEach(item => {
    const tokens = String(item.fact || '').split(/\s+/).filter(token => token.length >= 2);
    tokens.slice(0, 2).forEach(token => {
      const escaped = escapeHtml(token);
      html = html.replaceAll(escaped, `<mark class="knowledge-mark">${escaped}</mark>`);
    });
  });
  return html.replaceAll('\n', '<br />');
}

function renderImpact(impact) {
  return `
    <div class="impact-box">
      <strong>변화 분석</strong>
      <p class="muted">${escapeHtml(impact.summary)}</p>
      <div class="impact-grid">
        <div>${renderImpactList('언급 설정', impact.referenced_entities, item => `${item.type_label} · ${item.name}`)}</div>
        <div>${renderImpactList('관계 변화', impact.relation_changes, item => `${item.subject_name} → ${item.predicate} → ${item.object_name} (${item.change_type})`)}</div>
        <div>${renderImpactList('지식 변화', impact.knowledge_changes, item => `${item.knower_name}: ${item.fact} (${item.change_type})`)}</div>
      </div>
    </div>
  `;
}

function renderImpactList(title, items, formatter) {
  if (!items?.length) {
    return `<h4>${title}</h4><p class="muted">감지 없음</p>`;
  }
  return `<h4>${title}</h4><ul>${items.map(item => `<li>${escapeHtml(formatter(item))}</li>`).join('')}</ul>`;
}

function renderCodexStatus(status) {
  const node = document.getElementById('codex-status');
  if (status.connected) {
    node.className = 'status-pill ok';
    node.textContent = 'AI 연결됨';
    node.title = status.default_model ? `기본 모델: ${status.default_model}` : '';
  } else {
    node.className = 'status-pill error';
    node.textContent = 'AI 연결 안 됨';
    node.title = status.error ?? '';
  }
}

function populateModelOptions(status) {
  const models = status.available_models?.length ? status.available_models : [status.default_model || 'gpt-5.5'];
  const markup = models
    .map(model => `<option value="${escapeHtml(model)}">${escapeHtml(model)}${model === status.default_model ? ' (기본)' : ''}</option>`)
    .join('');
  const generateSelect = document.getElementById('model');
  const workflowSelect = document.getElementById('workflow-model');
  const marketWorkflowSelect = document.getElementById('market-workflow-model');
  const workspaceDesignSelect = document.getElementById('workspace-design-model');
  const workspaceChatSelect = document.getElementById('workspace-chat-model');
  const ontologyAgentSelect = document.getElementById('ontology-agent-model');
  generateSelect.innerHTML = markup;
  workflowSelect.innerHTML = markup;
  marketWorkflowSelect.innerHTML = markup;
  if (workspaceDesignSelect) workspaceDesignSelect.innerHTML = markup;
  if (workspaceChatSelect) workspaceChatSelect.innerHTML = markup;
  if (ontologyAgentSelect) ontologyAgentSelect.innerHTML = markup;
  if (status.default_model) generateSelect.value = status.default_model;
  if (status.default_model && workspaceDesignSelect) workspaceDesignSelect.value = status.default_model;
  if (status.default_model && workspaceChatSelect) workspaceChatSelect.value = status.default_model;
  if (status.default_model && ontologyAgentSelect) ontologyAgentSelect.value = status.default_model;
  renderOntologyAgentModelChoices(models, ontologyAgentSelect?.value || status.default_model || models[0]);
  const workflowDefault = models.includes('gpt-5.4-mini') ? 'gpt-5.4-mini' : (status.default_model || models[0]);
  workflowSelect.value = workflowDefault;
  marketWorkflowSelect.value = workflowDefault;
}

function renderOntologyAgentModelChoices(models, selectedModel) {
  const select = document.getElementById('ontology-agent-model');
  const container = document.getElementById('ontology-agent-model-buttons');
  if (!select || !container) return;
  const selected = models.includes(selectedModel) ? selectedModel : models[0];
  select.value = selected;
  container.innerHTML = models.map(model => `
    <button
      type="button"
      class="model-choice ${model === selected ? 'active' : ''}"
      data-ontology-agent-model="${escapeHtml(model)}"
      role="radio"
      aria-checked="${model === selected ? 'true' : 'false'}"
    >${escapeHtml(model)}</button>
  `).join('');
  container.querySelectorAll('[data-ontology-agent-model]').forEach(button => {
    button.addEventListener('click', () => {
      const model = button.dataset.ontologyAgentModel;
      select.value = model;
      container.querySelectorAll('[data-ontology-agent-model]').forEach(item => {
        const active = item.dataset.ontologyAgentModel === model;
        item.classList.toggle('active', active);
        item.setAttribute('aria-checked', active ? 'true' : 'false');
      });
    });
  });
}

function initializeSceneDefaults(payload) {
  const scenes = payload.scenes || [];
  const workflowSceneSelect = document.getElementById('workflow-scene-id');
  workflowSceneSelect.innerHTML = scenes
    .map(scene => `<option value="${scene.id}">${scene.chapter}장 · ${escapeHtml(scene.goal)}</option>`)
    .join('');
  const characters = (payload.entities || []).filter(entity => entity.entity_type === 'character');
  document.getElementById('pov_character_id').innerHTML = characters
    .map(entity => `<option value="${escapeHtml(entity.id)}">${escapeHtml(entity.name)}</option>`)
    .join('');
  if (!scenes.length) return;
  const latestScene = [...scenes].sort((a, b) => b.chapter - a.chapter)[0];
  document.getElementById('chapter').value = latestScene.chapter;
  if (characters.some(entity => entity.id === latestScene.pov_character_id)) {
    document.getElementById('pov_character_id').value = latestScene.pov_character_id;
  }
  workflowSceneSelect.value = latestScene.id;

  const writings = payload.writings || [];
  const marketEpisodeSelect = document.getElementById('market-episode-id');
  marketEpisodeSelect.innerHTML = writings
    .map(writing => `<option value="${writing.id}">${writing.episode ?? writing.chapter}화 · ${escapeHtml(writing.title.replace(/^\d+화 · /, ''))}</option>`)
    .join('');
  if (writings.length) {
    marketEpisodeSelect.value = selectedWritingId || writings[writings.length - 1].id;
  }
}

function toggleSceneFields() {
  const mode = document.getElementById('mode').value;
  document.getElementById('scene-fields').classList.toggle('hidden', mode !== 'scene');
}

function renderGenerationResult(payload) {
  const resultNode = document.getElementById('generator-result');
  document.getElementById('generator-meta').textContent = `사용 모델: ${payload.model}`;

  if (payload.mode === 'setting' && payload.setting) {
    lastAiArtifact = { type: 'setting_draft', payload: payload.setting };
    const item = payload.setting;
    resultNode.innerHTML = `
      <div class="card">
        <span class="badge">설정 초안</span>
        <h3>${escapeHtml(item.title)}</h3>
        <p>${escapeHtml(item.premise)}</p>
        <div class="list-block"><strong>세계 규칙</strong><ul>${item.world_rules.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>세력</strong><ul>${item.factions.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>장소</strong><ul>${item.places.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>갈등 씨앗</strong><ul>${item.plot_hooks.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      </div>
      <details class="card"><summary>원본 응답</summary><pre>${escapeHtml(payload.raw_text)}</pre></details>
    `;
    return;
  }

  if (payload.mode === 'scene' && payload.scene) {
    lastAiArtifact = { type: 'scene_draft', payload: payload.scene };
    const item = payload.scene;
    resultNode.innerHTML = `
      <div class="card">
        <span class="badge">장면 초안</span>
        <h3>${escapeHtml(item.title)}</h3>
        <p class="muted">${escapeHtml(item.summary)}</p>
        <div class="prose-block">${formatMultiline(item.draft)}</div>
        <div class="list-block"><strong>연속성 메모</strong><ul>${item.continuity_notes.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>추천 공개 사실</strong><ul>${item.suggested_revealed_facts.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      </div>
      <details class="card"><summary>원본 응답</summary><pre>${escapeHtml(payload.raw_text)}</pre></details>
    `;
  }
}

function renderWorkflowResult(payload) {
  lastAiArtifact = { type: 'scene_workflow', payload };
  const resultNode = document.getElementById('workflow-result');
  document.getElementById('workflow-meta').textContent = `장면: ${sceneDisplayName(payload.scene_id)} · 사용 모델: ${payload.model}`;

  resultNode.innerHTML = `
    <div class="workflow-grid">
      <div class="card workflow-card">
        <div class="workflow-head"><span class="badge">계획가</span><strong>장면 계획</strong></div>
        <p>${escapeHtml(payload.plan.objective)}</p>
        <div class="list-block"><strong>비트</strong><ul>${payload.plan.beats.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>필수 요소</strong><ul>${payload.plan.must_include.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>연속성 주의</strong><ul>${payload.plan.continuity_watchouts.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      </div>
      <div class="card workflow-card">
        <div class="workflow-head"><span class="badge">집필가</span><strong>장면 초안</strong></div>
        <h3>${escapeHtml(payload.draft.title)}</h3>
        <p class="muted">${escapeHtml(payload.draft.summary)}</p>
        <div class="prose-block">${formatMultiline(payload.draft.draft)}</div>
        <div class="list-block"><strong>연속성 메모</strong><ul>${payload.draft.continuity_notes.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>추천 공개 사실</strong><ul>${payload.draft.suggested_revealed_facts.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      </div>
      <div class="card workflow-card ${payload.review.verdict === 'approved' ? 'success-border' : 'issue'}">
        <div class="workflow-head">
          <span class="badge">검토자</span>
          <strong>검토 결과</strong>
          <span class="verdict-pill ${payload.review.verdict === 'approved' ? 'ok' : 'warn'}">${escapeHtml(payload.review.verdict)}</span>
        </div>
        <div class="list-block"><strong>강점</strong><ul>${payload.review.strengths.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>수정 제안</strong><ul>${payload.review.revision_notes.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>검증 이슈</strong>${renderValidationIssuesList(payload.review.validation_issues)}</div>
      </div>
    </div>
    <details class="card"><summary>계획 원문</summary><pre>${escapeHtml(payload.raw_plan_text)}</pre></details>
    <details class="card"><summary>집필 원문</summary><pre>${escapeHtml(payload.raw_draft_text)}</pre></details>
    <details class="card"><summary>검토 원문</summary><pre>${escapeHtml(payload.raw_review_text)}</pre></details>
  `;
}


function renderMarketWorkflowResult(payload) {
  lastAiArtifact = { type: 'market_writing_workflow', payload };
  const resultNode = document.getElementById('market-workflow-result');
  const episodeLabel = document.getElementById('market-episode-id')?.selectedOptions?.[0]?.textContent || payload.workspace_id;
  document.getElementById('market-workflow-meta').textContent = `${episodeLabel} · 사용 모델: ${payload.model}`;
  resultNode.innerHTML = `
    <div class="sequence-strip">${payload.sequence.map(step => `<span>${escapeHtml(step)}</span>`).join('')}</div>
    <div class="workflow-grid market-workflow-grid">
      <div class="card workflow-card">
        <div class="workflow-head"><span class="badge">시장 조사</span><strong>독자·장르 메타데이터</strong></div>
        <p>${escapeHtml(payload.market_research.positioning)}</p>
        <div class="list-block"><strong>타깃 독자</strong><ul>${payload.market_research.target_readers.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>유사작/장르 패턴</strong><ul>${payload.market_research.comparable_patterns.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>피해야 할 클리셰</strong><ul>${payload.market_research.avoid_cliches.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      </div>
      <div class="card workflow-card">
        <div class="workflow-head"><span class="badge">집필 전략</span><strong>화 목표와 후킹</strong></div>
        <p>${escapeHtml(payload.writing_strategy.episode_goal)}</p>
        <p class="muted">후킹: ${escapeHtml(payload.writing_strategy.hook)}</p>
        <div class="list-block"><strong>설정 초점</strong><ul>${payload.writing_strategy.ontology_focus.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>비트</strong><ul>${payload.writing_strategy.beats.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      </div>
      <div class="card workflow-card">
        <div class="workflow-head"><span class="badge">설정 기반 집필</span><strong>원고 초안</strong></div>
        <h3>${escapeHtml(payload.draft.title)}</h3>
        <p class="muted">${escapeHtml(payload.draft.summary)}</p>
        <div class="prose-block">${formatMultiline(payload.draft.draft)}</div>
        <div class="list-block"><strong>연속성 메모</strong><ul>${payload.draft.continuity_notes.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      </div>
      <div class="card workflow-card issue-soft">
        <div class="workflow-head"><span class="badge">편집자</span><strong>퇴고와 설정 업데이트</strong></div>
        <p>${escapeHtml(payload.editorial_update.revision_direction)}</p>
        <div class="list-block"><strong>설정 업데이트 후보</strong><ul>${payload.editorial_update.ontology_changes.map(v => `<li>${escapeHtml(v.kind)} · ${escapeHtml(v.target)} — ${escapeHtml(v.detail)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>라인 수정</strong><ul>${payload.editorial_update.line_edits.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>검증 이슈</strong>${renderValidationIssuesList(payload.editorial_update.validation_issues)}</div>
      </div>
    </div>
    <details class="card"><summary>시장 조사 원문</summary><pre>${escapeHtml(payload.raw_market_text)}</pre></details>
    <details class="card"><summary>집필 전략 원문</summary><pre>${escapeHtml(payload.raw_strategy_text)}</pre></details>
    <details class="card"><summary>집필 원문</summary><pre>${escapeHtml(payload.raw_draft_text)}</pre></details>
    <details class="card"><summary>편집 원문</summary><pre>${escapeHtml(payload.raw_editor_text)}</pre></details>
  `;
}

function renderValidationIssuesList(issues) {
  if (!issues?.length) return '<p class="muted">추가 검증 이슈 없음</p>';
  return `<ul>${issues.map(issue => `<li>${escapeHtml(issue.label || issue.code)} · 장면=${escapeHtml(sceneDisplayName(issue.scene_id))}${issue.fact ? ` · 사실=${escapeHtml(issue.fact)}` : ''}</li>`).join('')}</ul>`;
}

function formatMultiline(value) {
  return escapeHtml(value).replaceAll('\n', '<br />');
}

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;');
}

function renderWorkspaceDesignResult(payload) {
  lastAiArtifact = { type: 'workspace_blueprint', payload: payload.blueprint };
  const resultNode = document.getElementById('workspace-design-result');
  const blueprint = payload.blueprint;
  document.getElementById('workspace-design-meta').textContent = `설계 시퀀스: ${payload.sequence.join(' → ')} · 사용 모델: ${payload.model}`;
  resultNode.innerHTML = `
    <div class="sequence-strip">${payload.sequence.map(step => `<span>${escapeHtml(step)}</span>`).join('')}</div>
    <div class="workspace-blueprint card">
      <div class="workflow-head"><span class="badge">AI 세계관 설계</span><strong>${escapeHtml(blueprint.title)}</strong></div>
      <p>${escapeHtml(blueprint.premise)}</p>
      <div class="blueprint-meta">
        <span>장르 · ${escapeHtml(blueprint.genre)}</span>
        <span>검증 축 · ${escapeHtml(blueprint.focus)}</span>
      </div>
      <div class="market-result-grid">
        <div class="market-result-card"><strong>인물</strong><ul>${blueprint.characters.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="market-result-card"><strong>세력</strong><ul>${blueprint.factions.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="market-result-card"><strong>장소</strong><ul>${blueprint.places.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="market-result-card"><strong>초기 설정집</strong><ul>${[...(blueprint.core_relations || []), ...(blueprint.initial_knowledge || [])].map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      </div>
      <div class="list-block"><strong>오프닝 후킹</strong><ul>${[...(blueprint.opening_scenes || []), ...(blueprint.plot_hooks || [])].map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      <button id="workspace-apply-button" type="button" class="primary-button">설계안 적용</button>
    </div>
    <details class="card"><summary>원본 응답</summary><pre>${escapeHtml(payload.raw_text)}</pre></details>
  `;
  document.getElementById('workspace-apply-button').addEventListener('click', () => applyWorkspaceBlueprint(blueprint));
}

async function applyWorkspaceBlueprint(blueprint) {
  if (!(await saveIfDirty())) return;
  const unlockEditors = lockEditorsForNavigation();
  const button = document.getElementById('workspace-apply-button');
  const resultNode = document.getElementById('workspace-design-result');
  button.disabled = true;
  button.textContent = '워크스페이스 생성 중…';
  try {
    const payload = {
      name: blueprint.title,
      premise: blueprint.premise,
      genre: blueprint.genre,
      focus: blueprint.focus,
      characters: blueprint.characters || [],
      factions: blueprint.factions || [],
      places: blueprint.places || [],
      core_relations: blueprint.core_relations || [],
      initial_knowledge: blueprint.initial_knowledge || [],
      opening_scenes: blueprint.opening_scenes || [],
      plot_hooks: blueprint.plot_hooks || [],
    };
    const created = await postJson('/api/workspaces', payload);
    activeWorkspaceId = created.id;
    selectedWritingId = created.writings?.[0]?.id || null;
    await loadWorkspaceIndex();
    document.getElementById('workspace-select').value = created.id;
    await loadWorkspace(created.id);
    markActiveWorkspace();
    toggleWorkspaceCreate(false);
    activateMainTab('workspace');
    lastAiArtifact = { type: 'created_workspace', payload: created };
    resultNode.insertAdjacentHTML('afterbegin', `<div class="card success-border"><strong>새 워크스페이스가 생성되었습니다.</strong><p>${escapeHtml(created.project.name)} 작업실로 바로 전환했습니다.</p></div>`);
    document.getElementById('workspace-section').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } catch (error) {
    resultNode.insertAdjacentHTML('afterbegin', `<div class="card issue">워크스페이스 생성 실패: ${escapeHtml(errorText(error))}</div>`);
  } finally {
    unlockEditors();
    button.disabled = false;
    button.textContent = '설계안 적용';
  }
}


function renderWorkspaceChatResult(payload, userPrompt, { stream = false } = {}) {
  const resultNode = document.getElementById('workspace-chat-result');
  workspaceChatHistory.push({ role: 'user', content: userPrompt });
  workspaceChatHistory.push({ role: 'assistant', content: payload.answer });
  document.getElementById('workspace-chat-meta').textContent = `참조: ${escapeHtml(payload.context_summary)} · 사용 모델: ${payload.model}`;
  resultNode.insertAdjacentHTML('afterbegin', `
    <div class="chat-message user-message"><strong>사용자</strong><p>${escapeHtml(userPrompt)}</p></div>
    <div class="chat-message assistant-message">
      <strong>AI 피드백</strong>
      <p data-stream-target="workspace-chat-answer">${stream ? '' : escapeHtml(payload.answer)}</p>
      <div class="list-block"><strong>추가 후보</strong>${payload.proposed_additions?.length ? `<ul>${payload.proposed_additions.map(item => `<li>${escapeHtml(item.kind)} · ${escapeHtml(item.target)} — ${escapeHtml(item.detail)}</li>`).join('')}</ul>` : '<p class="muted">추가 후보 없음</p>'}</div>
      <div class="list-block"><strong>다음 질문</strong>${payload.follow_up_questions?.length ? `<ul>${payload.follow_up_questions.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul>` : '<p class="muted">제안 질문 없음</p>'}</div>
    </div>
  `);
  lastAiArtifact = { type: 'workspace_chat', payload };
}

async function handleWorkspaceChat(event) {
  event.preventDefault();
  const button = document.getElementById('workspace-chat-button');
  const prompt = document.getElementById('workspace-chat-prompt').value;
  const resultNode = document.getElementById('workspace-chat-result');
  const artifact = lastAiArtifact || { type: 'current_workspace', payload: workspacePayload };
  const payload = {
    workspace_id: activeWorkspaceId,
    prompt,
    model: document.getElementById('workspace-chat-model').value || undefined,
    artifact_type: artifact.type,
    artifact_payload: artifact.payload,
    conversation_history: workspaceChatHistory.slice(-8),
  };
  button.disabled = true;
  button.textContent = '답변 생성 중…';
  const stopProgress = streamAgentProgress(resultNode, [
    '요청과 최근 대화를 읽는 중입니다…',
    '현재 워크스페이스 설정을 함께 확인하는 중입니다…',
    '답변을 작성하는 중입니다…',
  ], { title: 'Agent가 답변을 준비하고 있습니다' });
  try {
    const data = await postJson('/api/ai/workspaces/chat', payload);
    stopProgress();
    renderWorkspaceChatResult(data, prompt, { stream: true });
    await typewriterText(document.querySelector('[data-stream-target="workspace-chat-answer"]'), data.answer || '');
    document.getElementById('workspace-chat-prompt').value = '';
  } catch (error) {
    stopProgress();
    resultNode.insertAdjacentHTML('afterbegin', `<div class="card issue">피드백/Q&A 실패: ${escapeHtml(errorText(error))}</div>`);
  } finally {
    button.disabled = false;
    button.textContent = '이어서 묻기';
  }
}

function renderOntologyAgentResult(payload, userPrompt, { stream = false } = {}) {
  const resultNode = document.getElementById('ontology-agent-result');
  ontologyAgentHistory = payload.conversation_history || [
    ...ontologyAgentHistory,
    { role: 'user', content: userPrompt },
    { role: 'assistant', content: payload.answer },
  ];
  document.getElementById('ontology-agent-meta').textContent = `전체 설정 전달 · 후보 ${payload.extracted_candidates?.length || 0}개 분리`;
  resultNode.insertAdjacentHTML('afterbegin', `
    <div class="chat-message user-message"><strong>사용자</strong><p>${escapeHtml(userPrompt)}</p></div>
    <div class="chat-message assistant-message">
      <strong>설정 Agent</strong>
      <p data-stream-target="ontology-agent-answer">${stream ? '' : escapeHtml(payload.answer)}</p>
      <div class="sequence-strip compact-sequence">${(payload.workflow || []).map(step => `<span>${escapeHtml(step)}</span>`).join('')}</div>
      <div class="list-block"><strong>추출된 업데이트 후보</strong>${payload.extracted_candidates?.length ? `<ul>${payload.extracted_candidates.map(candidate => `<li>${escapeHtml(candidate.target_type)} · ${escapeHtml(candidate.target_name)} — ${escapeHtml(candidate.description || '')}</li>`).join('')}</ul>` : '<p class="muted">추출 후보 없음</p>'}</div>
    </div>
  `);
  if (payload.extracted_candidates?.length) {
    const byId = new Map((workspacePayload.ontology_candidates || []).map(candidate => [candidate.id, candidate]));
    payload.extracted_candidates.forEach(candidate => byId.set(candidate.id, candidate));
    workspacePayload.ontology_candidates = Array.from(byId.values());
    renderOntologyCandidates(workspacePayload.ontology_candidates);
  }
}

async function handleOntologyAgentChat(event) {
  event.preventDefault();
  const button = document.getElementById('ontology-agent-button');
  const promptNode = document.getElementById('ontology-agent-prompt');
  const resultNode = document.getElementById('ontology-agent-result');
  const prompt = promptNode.value.trim();
  if (!prompt) return;
  const payload = {
    prompt,
    model: document.getElementById('ontology-agent-model')?.value || undefined,
    conversation_history: ontologyAgentHistory.slice(-8),
  };
  button.disabled = true;
  button.textContent = '설정 분석 중…';
  document.getElementById('ontology-agent-meta').textContent = '전체 설정을 전달하고 후보를 분리 중입니다…';
  const stopProgress = streamAgentProgress(resultNode, [
    '전체 설정과 최근 대화를 묶는 중입니다…',
    '관계·사건·지식 흐름을 확인하는 중입니다…',
    '답변과 설정 업데이트 후보를 나누는 중입니다…',
  ], { title: '설정 Agent가 작업 중입니다' });
  try {
    const data = await postJson(`/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/ontology-agent/chat`, payload);
    stopProgress();
    renderOntologyAgentResult(data, prompt, { stream: true });
    await typewriterText(document.querySelector('[data-stream-target="ontology-agent-answer"]'), data.answer || '');
    promptNode.value = '';
  } catch (error) {
    stopProgress();
    resultNode.insertAdjacentHTML('afterbegin', `<div class="card issue">설정 Agent 실패: ${escapeHtml(errorText(error))}</div>`);
  } finally {
    button.disabled = false;
    button.textContent = '설정 Agent와 대화';
  }
}

async function handleWorkspaceDesign(event) {
  event.preventDefault();
  const button = document.getElementById('workspace-design-button');
  const resultNode = document.getElementById('workspace-design-result');
  const payload = {
    prompt: document.getElementById('workspace-design-prompt').value,
    model: document.getElementById('workspace-design-model').value || undefined,
  };
  button.disabled = true;
  button.textContent = '세계관 설계 중…';
  document.getElementById('workspace-design-meta').textContent = '';
  resultNode.innerHTML = '<div class="card">AI가 장르 약속, 세계 규칙, 인물·세력·장소, 초기 설정집을 나누어 설계 중입니다…</div>';
  try {
    const data = await postJson('/api/ai/workspaces/design', payload);
    renderWorkspaceDesignResult(data);
  } catch (error) {
    resultNode.innerHTML = `<div class="card issue">세계관 설계 실패: ${escapeHtml(errorText(error))}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = 'AI 세계관 설계';
  }
}

async function handleGenerate(event) {
  event.preventDefault();
  const button = document.getElementById('generate-button');
  const resultNode = document.getElementById('generator-result');
  const mode = document.getElementById('mode').value;
  const payload = {
    workspace_id: activeWorkspaceId,
    mode,
    prompt: document.getElementById('prompt').value,
    model: document.getElementById('model').value || undefined,
  };
  if (mode === 'scene') {
    payload.chapter = Number(document.getElementById('chapter').value);
    payload.pov_character_id = document.getElementById('pov_character_id').value;
  }
  button.disabled = true;
  button.textContent = '생성 중…';
  document.getElementById('generator-meta').textContent = '';
  resultNode.innerHTML = '<div class="card">Codex가 초안을 생성하고 있습니다…</div>';
  try {
    const data = await postJson('/api/ai/generate', payload);
    renderGenerationResult(data);
  } catch (error) {
    resultNode.innerHTML = `<div class="card issue">생성 실패: ${escapeHtml(errorText(error))}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = '초안 생성';
  }
}

async function handleSceneWorkflow(event) {
  event.preventDefault();
  const button = document.getElementById('workflow-button');
  const resultNode = document.getElementById('workflow-result');
  const payload = {
    workspace_id: activeWorkspaceId,
    scene_id: document.getElementById('workflow-scene-id').value,
    model: document.getElementById('workflow-model').value || undefined,
    prompt: document.getElementById('workflow-prompt').value,
  };
  button.disabled = true;
  button.textContent = '워크플로우 실행 중…';
  document.getElementById('workflow-meta').textContent = '';
  resultNode.innerHTML = '<div class="card">계획가와 집필가, 검토자가 장면을 협업 중입니다…</div>';
  try {
    const data = await postJson('/api/ai/workflows/scene', payload);
    renderWorkflowResult(data);
  } catch (error) {
    resultNode.innerHTML = `<div class="card issue">워크플로우 실패: ${escapeHtml(errorText(error))}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = '워크플로우 실행';
  }
}


async function handleMarketWorkflow(event) {
  event.preventDefault();
  const button = document.getElementById('market-workflow-button');
  const resultNode = document.getElementById('market-workflow-result');
  const payload = {
    workspace_id: activeWorkspaceId,
    episode_id: document.getElementById('market-episode-id').value,
    model: document.getElementById('market-workflow-model').value || undefined,
    prompt: document.getElementById('market-workflow-prompt').value,
  };
  button.disabled = true;
  button.textContent = '시퀀스 실행 중…';
  document.getElementById('market-workflow-meta').textContent = '';
  resultNode.innerHTML = '<div class="card">시장 조사, 집필, 편집 에이전트가 순서대로 작업 중입니다…</div>';
  try {
    const data = await postJson('/api/ai/workflows/market-writing', payload);
    renderMarketWorkflowResult(data);
  } catch (error) {
    resultNode.innerHTML = `<div class="card issue">시퀀스 실패: ${escapeHtml(errorText(error))}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = '시퀀스 실행';
  }
}

async function handleAnalysis(event) {
  event.preventDefault();
  const button = document.getElementById('analysis-button');
  const resultNode = document.getElementById('analysis-result');
  const payload = {
    title: document.getElementById('analysis-title').value || '새 글',
    body: document.getElementById('analysis-body').value,
  };
  button.disabled = true;
  button.textContent = '분석 중…';
  resultNode.innerHTML = '<div class="card">본문에서 설정 변화를 찾는 중입니다…</div>';
  try {
    const data = await postJson(`/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/analyze-text`, payload);
    resultNode.innerHTML = `<div class="card"><h3>${escapeHtml(data.title)}</h3>${renderImpact(data.impact)}</div>`;
  } catch (error) {
    resultNode.innerHTML = `<div class="card issue">분석 실패: ${escapeHtml(errorText(error))}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = '변화 분석';
  }
}

async function boot() {
  initializeMainTabs();
  initializeActivityBar();
  initializePanelResizers();
  initializeWorkspaceCreateToggle();
  await loadWorkspaceIndex();
  if (!workspaceIndex.workspaces.some(item => item.id === activeWorkspaceId) && workspaceIndex.workspaces.length) {
    activeWorkspaceId = workspaceIndex.workspaces[0].id;
    document.getElementById('workspace-select').value = activeWorkspaceId;
  }
  await Promise.all([loadWorkspace(activeWorkspaceId), loadCodexStatus()]);
  document.getElementById('workspace-select').addEventListener('change', async event => {
    if (!(await saveIfDirty())) {
      event.target.value = activeWorkspaceId;
      return;
    }
    const unlockEditors = lockEditorsForNavigation();
    try {
      await loadWorkspace(event.target.value);
    } finally {
      unlockEditors();
    }
    markActiveWorkspace();
  });
  document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
      event.preventDefault();
      if (selectedWritingId && document.getElementById(`writing-body-${selectedWritingId}`)) saveWritingDraft(selectedWritingId);
    }
  });
  window.addEventListener('beforeunload', event => {
    if (!dirtyWritingId) return;
    event.preventDefault();
    event.returnValue = '';
  });
  document.querySelector('[data-logout]')?.addEventListener('click', logout);
  document.querySelector('[data-switch-workspace]')?.addEventListener('click', () => {
    activateMainTab('workspace');
    document.getElementById('workspace-section')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });
  document.getElementById('mode').addEventListener('change', toggleSceneFields);
  document.getElementById('generator-form').addEventListener('submit', handleGenerate);
  document.getElementById('workspace-design-form').addEventListener('submit', handleWorkspaceDesign);
  document.getElementById('workspace-chat-form').addEventListener('submit', handleWorkspaceChat);
  document.getElementById('ontology-agent-form').addEventListener('submit', handleOntologyAgentChat);
  document.getElementById('ontology-agent-button').addEventListener('click', event => {
    event.preventDefault();
    document.getElementById('ontology-agent-form').requestSubmit();
  });
  document.getElementById('scene-workflow-form').addEventListener('submit', handleSceneWorkflow);
  document.getElementById('market-workflow-form').addEventListener('submit', handleMarketWorkflow);
  document.getElementById('next-episode-form').addEventListener('submit', handleNextEpisode);
  document.getElementById('analysis-form').addEventListener('submit', handleAnalysis);
  toggleSceneFields();
}

boot().catch((error) => {
  document.body.insertAdjacentHTML('beforeend', `<pre class="card">화면 로딩 실패: ${escapeHtml(errorText(error))}</pre>`);
});
