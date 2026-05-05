let workspacePayload = null;
let codexStatus = null;

async function loadWorkspace() {
  const response = await fetch('/api/workspace');
  const payload = await response.json();
  workspacePayload = payload;

  renderProject(payload.project);
  renderSummary(payload.summary);
  renderEntities(payload.entities);
  renderScenes(payload.scenes, payload.scene_validation_issues);
  renderIssues(payload.scene_validation_issues);
  renderRelations(payload.relations);
  initializeSceneDefaults(payload);
}

async function loadCodexStatus() {
  const response = await fetch('/api/ai/codex/status');
  codexStatus = await response.json();
  renderCodexStatus(codexStatus);
  populateModelOptions(codexStatus);
}

function renderProject(project) {
  document.getElementById('project').innerHTML = `
    <div class="card">
      <h3>${project.name}</h3>
      <p>${project.premise}</p>
      <p class="muted">Genre: ${project.genre}</p>
      <p class="muted">Focus: ${project.focus}</p>
    </div>
  `;
}

function renderSummary(summary) {
  document.getElementById('summary').innerHTML = Object.entries(summary)
    .map(([key, value]) => `
      <div class="stat">
        <div class="stat-value">${value}</div>
        <div class="stat-label">${key.replaceAll('_', ' ')}</div>
      </div>
    `)
    .join('');
}

function renderEntities(entities) {
  document.getElementById('entities').innerHTML = entities.map(entity => `
    <div class="card">
      <span class="badge">${entity.entity_type}</span>
      <h3>${entity.name}</h3>
      <p>${entity.summary}</p>
      ${entity.desires?.length ? `<p class="muted">Desire: ${entity.desires.join(', ')}</p>` : ''}
      ${entity.ideology ? `<p class="muted">Ideology: ${entity.ideology}</p>` : ''}
      ${entity.region ? `<p class="muted">Region: ${entity.region}</p>` : ''}
      <p class="muted">ID: ${entity.id}</p>
    </div>
  `).join('');
}

function renderScenes(scenes, issues) {
  const sceneIssueMap = new Map();
  for (const issue of issues) {
    sceneIssueMap.set(issue.scene_id, (sceneIssueMap.get(issue.scene_id) || 0) + 1);
  }

  document.getElementById('scenes').innerHTML = scenes.map(scene => `
    <div class="card">
      <span class="badge">chapter ${scene.chapter}</span>
      <h3>${scene.id}</h3>
      <p>${scene.goal}</p>
      <p class="muted">Conflict: ${scene.conflict}</p>
      <p class="muted">POV: ${scene.pov_character_id}</p>
      <p class="muted">Participants: ${scene.participant_ids.join(', ')}</p>
      <p class="muted">Validation issues: ${sceneIssueMap.get(scene.id) || 0}</p>
    </div>
  `).join('');
}

function renderIssues(issues) {
  document.getElementById('issues').innerHTML = issues.map(issue => `
    <div class="card issue">
      <h4>${issue.code}</h4>
      <p class="muted">Scene: ${issue.scene_id}</p>
      <p class="muted">Entity: ${issue.entity_id}</p>
      ${issue.fact ? `<p>Fact: ${issue.fact}</p>` : ''}
    </div>
  `).join('');
}

function renderRelations(relations) {
  document.getElementById('relations').innerHTML = relations.map(relation => `
    <div class="card">
      <h4>${relation.subject_id} → ${relation.predicate} → ${relation.object_id}</h4>
      <p class="muted">Visibility: ${relation.visibility}</p>
      <p class="muted">Span: ${relation.span.start_chapter ?? 'start'} ~ ${relation.span.end_chapter ?? 'ongoing'}</p>
    </div>
  `).join('');
}

function renderCodexStatus(status) {
  const node = document.getElementById('codex-status');
  if (status.connected) {
    node.className = 'status-pill ok';
    node.textContent = `연결됨 · ${status.default_model ?? 'model unknown'}`;
  } else {
    node.className = 'status-pill error';
    node.textContent = `연결 안 됨 · ${status.error ?? 'unknown error'}`;
  }
}

function populateModelOptions(status) {
  const models = status.available_models?.length ? status.available_models : [status.default_model || 'gpt-5.5'];
  const markup = models.map(model => `<option value="${model}">${model}</option>`).join('');

  const generateSelect = document.getElementById('model');
  const workflowSelect = document.getElementById('workflow-model');
  generateSelect.innerHTML = markup;
  workflowSelect.innerHTML = markup;

  if (status.default_model) {
    generateSelect.value = status.default_model;
  }

  const workflowDefault = models.includes('gpt-5.4-mini')
    ? 'gpt-5.4-mini'
    : (status.default_model || models[0]);
  workflowSelect.value = workflowDefault;
}

function initializeSceneDefaults(payload) {
  const scenes = payload.scenes || [];
  const workflowSceneSelect = document.getElementById('workflow-scene-id');
  workflowSceneSelect.innerHTML = scenes
    .map(scene => `<option value="${scene.id}">chapter ${scene.chapter} · ${scene.id} · ${scene.goal}</option>`)
    .join('');

  if (!scenes.length) {
    return;
  }

  const latestScene = [...scenes].sort((a, b) => b.chapter - a.chapter)[0];
  document.getElementById('chapter').value = latestScene.chapter;
  document.getElementById('pov_character_id').value = latestScene.pov_character_id;
  workflowSceneSelect.value = latestScene.id;
}

function toggleSceneFields() {
  const mode = document.getElementById('mode').value;
  document.getElementById('scene-fields').classList.toggle('hidden', mode !== 'scene');
}

function renderGenerationResult(payload) {
  const resultNode = document.getElementById('generator-result');
  const metaNode = document.getElementById('generator-meta');
  metaNode.textContent = `model: ${payload.model}`;

  if (payload.mode === 'setting' && payload.setting) {
    const item = payload.setting;
    resultNode.innerHTML = `
      <div class="card">
        <span class="badge">설정 초안</span>
        <h3>${item.title}</h3>
        <p>${item.premise}</p>
        <div class="list-block"><strong>세계 규칙</strong><ul>${item.world_rules.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>세력</strong><ul>${item.factions.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>장소</strong><ul>${item.places.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>갈등 씨앗</strong><ul>${item.plot_hooks.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      </div>
      <details class="card"><summary>원본 JSON 응답</summary><pre>${escapeHtml(payload.raw_text)}</pre></details>
    `;
    return;
  }

  if (payload.mode === 'scene' && payload.scene) {
    const item = payload.scene;
    resultNode.innerHTML = `
      <div class="card">
        <span class="badge">장면 초안</span>
        <h3>${escapeHtml(item.title)}</h3>
        <p class="muted">${escapeHtml(item.summary)}</p>
        <div class="prose-block">${formatMultiline(item.draft)}</div>
        <div class="list-block"><strong>연속성 메모</strong><ul>${item.continuity_notes.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>추천 revealed facts</strong><ul>${item.suggested_revealed_facts.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      </div>
      <details class="card"><summary>원본 JSON 응답</summary><pre>${escapeHtml(payload.raw_text)}</pre></details>
    `;
  }
}

function renderWorkflowResult(payload) {
  const resultNode = document.getElementById('workflow-result');
  const metaNode = document.getElementById('workflow-meta');
  metaNode.textContent = `scene: ${payload.scene_id} · model: ${payload.model}`;

  resultNode.innerHTML = `
    <div class="workflow-grid">
      <div class="card workflow-card">
        <div class="workflow-head">
          <span class="badge">Planner</span>
          <strong>장면 계획</strong>
        </div>
        <p>${escapeHtml(payload.plan.objective)}</p>
        <div class="list-block"><strong>비트</strong><ul>${payload.plan.beats.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>반드시 넣을 것</strong><ul>${payload.plan.must_include.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>연속성 주의</strong><ul>${payload.plan.continuity_watchouts.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      </div>

      <div class="card workflow-card">
        <div class="workflow-head">
          <span class="badge">Writer</span>
          <strong>장면 초안</strong>
        </div>
        <h3>${escapeHtml(payload.draft.title)}</h3>
        <p class="muted">${escapeHtml(payload.draft.summary)}</p>
        <div class="prose-block">${formatMultiline(payload.draft.draft)}</div>
        <div class="list-block"><strong>연속성 메모</strong><ul>${payload.draft.continuity_notes.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>추천 revealed facts</strong><ul>${payload.draft.suggested_revealed_facts.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
      </div>

      <div class="card workflow-card ${payload.review.verdict === 'approved' ? 'success-border' : 'issue'}">
        <div class="workflow-head">
          <span class="badge">Critic</span>
          <strong>검토 결과</strong>
          <span class="verdict-pill ${payload.review.verdict === 'approved' ? 'ok' : 'warn'}">${escapeHtml(payload.review.verdict)}</span>
        </div>
        <div class="list-block"><strong>강점</strong><ul>${payload.review.strengths.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>수정 제안</strong><ul>${payload.review.revision_notes.map(v => `<li>${escapeHtml(v)}</li>`).join('')}</ul></div>
        <div class="list-block"><strong>Validator 이슈</strong>${renderValidationIssuesList(payload.review.validation_issues)}</div>
      </div>
    </div>
    <details class="card"><summary>Planner raw</summary><pre>${escapeHtml(payload.raw_plan_text)}</pre></details>
    <details class="card"><summary>Writer raw</summary><pre>${escapeHtml(payload.raw_draft_text)}</pre></details>
    <details class="card"><summary>Critic raw</summary><pre>${escapeHtml(payload.raw_review_text)}</pre></details>
  `;
}

function renderValidationIssuesList(issues) {
  if (!issues?.length) {
    return '<p class="muted">추가 validator 이슈 없음</p>';
  }
  return `<ul>${issues.map(issue => `<li>${escapeHtml(issue.code)} · scene=${escapeHtml(issue.scene_id)}${issue.fact ? ` · fact=${escapeHtml(issue.fact)}` : ''}</li>`).join('')}</ul>`;
}

function formatMultiline(value) {
  return escapeHtml(value).replaceAll('\n', '<br />');
}

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;');
}

async function handleGenerate(event) {
  event.preventDefault();
  const button = document.getElementById('generate-button');
  const resultNode = document.getElementById('generator-result');
  const metaNode = document.getElementById('generator-meta');
  const mode = document.getElementById('mode').value;
  const payload = {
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
  metaNode.textContent = '';
  resultNode.innerHTML = '<div class="card">Codex가 초안을 생성하고 있습니다…</div>';

  try {
    const response = await fetch('/api/ai/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || JSON.stringify(data));
    }
    renderGenerationResult(data);
  } catch (error) {
    console.error(error);
    resultNode.innerHTML = `<div class="card issue">생성 실패: ${escapeHtml(String(error))}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = '초안 생성';
  }
}

async function handleSceneWorkflow(event) {
  event.preventDefault();
  const button = document.getElementById('workflow-button');
  const resultNode = document.getElementById('workflow-result');
  const metaNode = document.getElementById('workflow-meta');
  const payload = {
    scene_id: document.getElementById('workflow-scene-id').value,
    model: document.getElementById('workflow-model').value || undefined,
    prompt: document.getElementById('workflow-prompt').value,
  };

  button.disabled = true;
  button.textContent = '워크플로우 실행 중…';
  metaNode.textContent = '';
  resultNode.innerHTML = '<div class="card">Planner와 Writer, Critic이 장면을 협업 중입니다…</div>';

  try {
    const response = await fetch('/api/ai/workflows/scene', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || JSON.stringify(data));
    }
    renderWorkflowResult(data);
  } catch (error) {
    console.error(error);
    resultNode.innerHTML = `<div class="card issue">워크플로우 실패: ${escapeHtml(String(error))}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = '워크플로우 실행';
  }
}

async function boot() {
  await Promise.all([loadWorkspace(), loadCodexStatus()]);
  document.getElementById('mode').addEventListener('change', toggleSceneFields);
  document.getElementById('generator-form').addEventListener('submit', handleGenerate);
  document.getElementById('scene-workflow-form').addEventListener('submit', handleSceneWorkflow);
  toggleSceneFields();
}

boot().catch((error) => {
  console.error(error);
  document.body.insertAdjacentHTML('beforeend', `<pre class="card">Failed to load workspace: ${error}</pre>`);
});
