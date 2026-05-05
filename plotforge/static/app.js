async function loadWorkspace() {
  const response = await fetch('/api/workspace');
  const payload = await response.json();

  renderProject(payload.project);
  renderSummary(payload.summary);
  renderEntities(payload.entities);
  renderScenes(payload.scenes, payload.scene_validation_issues);
  renderIssues(payload.scene_validation_issues);
  renderRelations(payload.relations);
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

loadWorkspace().catch((error) => {
  console.error(error);
  document.body.insertAdjacentHTML('beforeend', `<pre class="card">Failed to load workspace: ${error}</pre>`);
});
