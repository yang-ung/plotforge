let authMode = 'login';

function setAuthMode(mode) {
  authMode = mode;
  document.querySelectorAll('[data-auth-mode]').forEach(tab => {
    const active = tab.dataset.authMode === mode;
    tab.classList.toggle('active', active);
    tab.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  document.querySelectorAll('[data-signup-only]').forEach(node => { node.hidden = mode !== 'signup'; });
  document.getElementById('auth-password').autocomplete = mode === 'signup' ? 'new-password' : 'current-password';
  document.getElementById('auth-submit').textContent = mode === 'signup' ? '가입하고 시작하기' : '로그인';
  showAuthError('');
}

function showAuthError(message) {
  const node = document.getElementById('auth-error');
  node.textContent = message;
  node.hidden = !message;
}

function authErrorMessage(payload, status) {
  const detail = payload?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) return '이메일과 비밀번호를 모두 입력해 주세요.';
  return `요청을 처리하지 못했어요 (HTTP ${status}).`;
}

async function submitAuth(event) {
  event.preventDefault();
  const button = document.getElementById('auth-submit');
  const body = {
    email: document.getElementById('auth-email').value.trim(),
    password: document.getElementById('auth-password').value,
  };
  if (!body.email || !body.password) {
    showAuthError('이메일과 비밀번호를 입력해 주세요.');
    return;
  }
  if (authMode === 'signup') {
    body.display_name = document.getElementById('auth-display-name').value.trim();
    const invite = document.getElementById('auth-invite-code');
    if (invite) body.invite_code = invite.value.trim();
  }
  button.disabled = true;
  showAuthError('');
  try {
    const response = await fetch(`/api/auth/${authMode}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const payload = await response.json().catch(() => null);
    if (!response.ok) {
      showAuthError(authErrorMessage(payload, response.status));
      return;
    }
    window.location.href = '/';
  } catch (error) {
    showAuthError('서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.');
  } finally {
    button.disabled = false;
  }
}

document.querySelectorAll('[data-auth-mode]').forEach(tab => {
  tab.addEventListener('click', () => setAuthMode(tab.dataset.authMode));
});
document.getElementById('auth-form').addEventListener('submit', submitAuth);
