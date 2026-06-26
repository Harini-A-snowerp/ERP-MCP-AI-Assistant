const API_BASE = '';
let isAuthenticated = false;
let sessionId = generateSessionId();
let tokenExpiryTime = null;
let tokenTimerInterval = null;

function generateSessionId() {
  return 'session_' + Math.random().toString(36).substr(2, 9);
}

document.addEventListener('DOMContentLoaded', () => {
  setupEventListeners();
  setupTextareaAutoResize();
});

function setupEventListeners() {
  const btnLogin = document.getElementById('btn-login');
  const btnLoginWelcome = document.getElementById('btn-login-welcome');
  const btnSignout = document.getElementById('btn-signout');
  const btnSend = document.getElementById('btn-send');
  const chatInput = document.getElementById('chat-input');
  const btnClearChat = document.getElementById('btn-clear-chat');
  const btnClearAudit = document.getElementById('btn-clear-audit');

  if (btnLogin) btnLogin.addEventListener('click', handleLogin);
  if (btnLoginWelcome) btnLoginWelcome.addEventListener('click', handleLogin);
  if (btnSignout) btnSignout.addEventListener('click', handleSignOut);
  if (btnSend) btnSend.addEventListener('click', handleSendMessage);

  if (chatInput) {
    chatInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        handleSendMessage();
      }
    });
  }

  document.querySelectorAll('.quick-prompt-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const prompt = btn.getAttribute('data-prompt');
      const input = document.getElementById('chat-input');
      if (input) {
        input.value = prompt;
        input.focus();
      }
    });
  });

  if (btnClearChat) {
    btnClearChat.addEventListener('click', () => {
      const container = document.getElementById('chat-messages');
      if (container) container.innerHTML = '';
    });
  }

  if (btnClearAudit) {
    btnClearAudit.addEventListener('click', () => {
      const container = document.getElementById('audit-entries');
      if (container) {
        container.innerHTML = `
          <div class="audit-empty">
            <i class="fas fa-shield-alt"></i>
            <p>No activity yet</p>
            <span>Audit entries will appear here</span>
          </div>
        `;
      }
    });
  }
}

function setupTextareaAutoResize() {
  const textarea = document.getElementById('chat-input');
  if (!textarea) return;
  textarea.addEventListener('input', () => {
    textarea.style.height = 'auto';
    textarea.style.height = Math.min(textarea.scrollHeight, 120) + 'px';
  });
}

async function handleLogin() {
  const authLoading = document.getElementById('auth-loading');
  const btnLogin = document.getElementById('btn-login');
  const btnLoginWelcome = document.getElementById('btn-login-welcome');

  if (authLoading) authLoading.classList.remove('hidden');
  if (btnLogin) btnLogin.classList.add('hidden');
  if (btnLoginWelcome) {
    btnLoginWelcome.disabled = true;
    btnLoginWelcome.textContent = 'Opening browser...';
  }

  try {
    const response = await fetch(`${API_BASE}/api/authenticate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' }
    });
    const data = await response.json();

    if (data.success) {
      handleAuthSuccess(data);
    } else {
      handleAuthError(data.error || 'Authentication failed.');
    }
  } catch (error) {
    handleAuthError('Connection error: ' + error.message);
  }
}

function handleAuthSuccess(data) {
  isAuthenticated = true;
  const user = data.user || {};

  document.getElementById('nav-signin')?.classList.add('hidden');
  document.getElementById('nav-user-info')?.classList.remove('hidden');
  document.getElementById('nav-user-name').textContent = user.name || 'User';
  document.getElementById('nav-user-role').textContent = (user.roles || ['User']).join(', ');
  document.getElementById('user-avatar').textContent = (user.name || 'U').charAt(0).toUpperCase();
  document.querySelector('.auth-status-dot')?.classList.replace('unauthenticated', 'authenticated');

  document.getElementById('login-panel')?.classList.add('hidden');
  document.getElementById('user-panel')?.classList.remove('hidden');
  document.getElementById('auth-loading')?.classList.add('hidden');

  document.getElementById('user-fullname').textContent = user.name || 'User';
  document.getElementById('user-email').textContent = user.email || 'unknown';
  document.getElementById('user-roles').textContent = (user.roles || ['User']).join(', ');

  tokenExpiryTime = Date.now() + ((user.exp_minutes || 0) * 60 * 1000);
  startTokenTimer();

  updateToolsList(data.tools || []);

  document.getElementById('welcome-screen')?.classList.add('hidden');
  document.getElementById('chat-interface')?.classList.remove('hidden');

  let welcomeText = `Welcome ${user.name || 'User'}! 🎉 I am your ERP AI Assistant. You have access to ${data.tools.length} tools based on your role as <strong>${(user.roles || ['User']).join(', ')}</strong>. How can I help you today? `;
  const roles = user.roles || [];
  if (roles.includes('FinanceApprovers') && !roles.includes('InventoryUsers')) {
    welcomeText += 'You can ask me anything about your invoices or purchase orders.';
  } else if (roles.includes('InventoryUsers') && !roles.includes('FinanceApprovers')) {
    welcomeText += 'You can ask me anything about your inventory.';
  } else {
    welcomeText += 'You can ask me anything about your invoices, purchase orders, or inventory.';
  }
  addMessage('assistant', welcomeText);

  // Show/hide quick prompts based on user roles
  document.querySelectorAll('.quick-prompt-btn').forEach(btn => {
    const prompt = btn.getAttribute('data-prompt').toLowerCase();
    const isInventoryPrompt = prompt.includes('inventory') || prompt.includes('stock');
    const isFinancePrompt = prompt.includes('invoice') || prompt.includes('purchase order') || prompt.includes('spend') || prompt.includes('aging');
    
    if (roles.includes('FinanceApprovers') && !roles.includes('InventoryUsers')) {
      if (isInventoryPrompt) {
        btn.classList.add('hidden');
      } else {
        btn.classList.remove('hidden');
      }
    } else if (roles.includes('InventoryUsers') && !roles.includes('FinanceApprovers')) {
      if (isFinancePrompt) {
        btn.classList.add('hidden');
      } else {
        btn.classList.remove('hidden');
      }
    } else {
      btn.classList.remove('hidden');
    }
  });

  addAuditEntry(`LOGIN | ${user.email || 'unknown'} | ${(user.roles || ['User']).join(', ')} | SUCCESS`);
}

function handleAuthError(errorMsg) {
  document.getElementById('auth-loading')?.classList.add('hidden');
  document.getElementById('btn-login')?.classList.remove('hidden');
  const btnLoginWelcome = document.getElementById('btn-login-welcome');
  if (btnLoginWelcome) {
    btnLoginWelcome.disabled = false;
    btnLoginWelcome.innerHTML = '<i class="fab fa-microsoft"></i> Sign in with Microsoft to Get Started';
  }
  addAuditEntry(`AUTH_FAILED | UNKNOWN | ${errorMsg}`, 'auth-failed');
  alert('Authentication failed: ' + errorMsg);
}

async function handleSignOut() {
  try {
    await fetch(`${API_BASE}/api/signout`, { method: 'POST' });
  } catch (error) {
    console.warn('Sign out failed', error);
  }

  isAuthenticated = false;
  clearInterval(tokenTimerInterval);

  document.getElementById('nav-user-info')?.classList.add('hidden');
  document.getElementById('nav-signin')?.classList.remove('hidden');
  document.getElementById('user-panel')?.classList.add('hidden');
  document.getElementById('login-panel')?.classList.remove('hidden');
  document.getElementById('chat-interface')?.classList.add('hidden');
  document.getElementById('welcome-screen')?.classList.remove('hidden');
  document.getElementById('btn-login')?.classList.remove('hidden');
  document.getElementById('chat-messages').innerHTML = '';
  document.getElementById('tools-list').innerHTML = '<p class="tools-empty">Sign in to see your available tools</p>';
  document.getElementById('tool-count').textContent = '0';
  document.querySelector('.auth-status-dot')?.classList.replace('authenticated', 'unauthenticated');

  document.querySelectorAll('.quick-prompt-btn').forEach(btn => {
    btn.classList.remove('hidden');
  });

  addAuditEntry('LOGOUT | USER | SUCCESS');
}

function startTokenTimer() {
  clearInterval(tokenTimerInterval);
  tokenTimerInterval = setInterval(() => {
    const now = Date.now();
    const remaining = tokenExpiryTime - now;
    const tokenCountdown = document.getElementById('token-countdown');

    if (remaining <= 0) {
      clearInterval(tokenTimerInterval);
      tokenCountdown.textContent = 'Expired';
      document.getElementById('token-timer').style.color = '#EF4444';
      addAuditEntry('TOKEN_EXPIRED | SESSION ENDED', 'auth-failed');
      return;
    }

    const minutes = Math.floor(remaining / 60000);
    const seconds = Math.floor((remaining % 60000) / 1000);
    tokenCountdown.textContent = `${minutes}m ${seconds}s`;

    if (minutes < 5) {
      document.getElementById('token-timer').style.color = '#EF4444';
    } else if (minutes < 15) {
      document.getElementById('token-timer').style.color = '#F59E0B';
    } else {
      document.getElementById('token-timer').style.color = '#F59E0B';
    }
  }, 1000);
}

function updateToolsList(tools) {
  const container = document.getElementById('tools-list');
  document.getElementById('tool-count').textContent = tools.length;
  if (!container) return;

  if (!tools.length) {
    container.innerHTML = '<p class="tools-empty">No tools available for your role</p>';
    return;
  }

  container.innerHTML = tools.map(tool => `
    <div class="tool-item">
      <i class="fas fa-check-circle"></i>
      ${tool.name}
    </div>
  `).join('');
}

async function handleSendMessage() {
  const input = document.getElementById('chat-input');
  if (!input) return;
  const message = input.value.trim();

  if (!message) return;
  if (!isAuthenticated) {
    alert('Please sign in first');
    return;
  }

  input.value = '';
  input.style.height = 'auto';
  document.getElementById('btn-send').disabled = true;

  addMessage('user', message);
  const typingId = showTypingIndicator();

  try {
    const response = await fetch(`${API_BASE}/api/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, session_id: sessionId })
    });
    const data = await response.json();

    removeTypingIndicator(typingId);
    if (data.success) {
      addMessage('assistant', data.response);
      if (Array.isArray(data.audit_entries)) {
        data.audit_entries.forEach(entry => addAuditEntry(entry));
      }
    } else {
      addMessage('assistant', '⚠️ Error: ' + (data.error || 'Unknown error occurred'));
      addAuditEntry(`ERROR | ${data.error || 'unknown'}`, 'denied');
    }
  } catch (error) {
    removeTypingIndicator(typingId);
    addMessage('assistant', '⚠️ Connection error. Please check the server is running.');
  } finally {
    document.getElementById('btn-send').disabled = false;
    input.focus();
  }
}

function addMessage(role, content) {
  const container = document.getElementById('chat-messages');
  if (!container) return;
  const time = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const avatarIcon = role === 'user' ? '<i class="fas fa-user"></i>' : '<i class="fas fa-robot"></i>';

  const div = document.createElement('div');
  div.className = `message ${role}`;
  div.innerHTML = `
    <div class="message-avatar">${avatarIcon}</div>
    <div>
      <div class="message-content">${formatMessage(content)}</div>
      <div class="message-time">${time}</div>
    </div>
  `;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
}

function formatMessage(content) {
  return content
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.*?)\*/g, '<em>$1</em>')
    .replace(/`(.*?)`/g, '<code style="background:#0F172A;padding:2px 6px;border-radius:4px;font-family:monospace;font-size:12px;">$1</code>')
    .replace(/\n/g, '<br>');
}

function showTypingIndicator() {
  const container = document.getElementById('chat-messages');
  if (!container) return null;
  const id = 'typing_' + Date.now();
  const div = document.createElement('div');
  div.id = id;
  div.className = 'message assistant';
  div.innerHTML = `
    <div class="message-avatar">
      <i class="fas fa-robot"></i>
    </div>
    <div class="message-content">
      <div class="typing-indicator">
        <div class="typing-dot"></div>
        <div class="typing-dot"></div>
        <div class="typing-dot"></div>
      </div>
    </div>
  `;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
  return id;
}

function removeTypingIndicator(id) {
  if (!id) return;
  const el = document.getElementById(id);
  if (el) el.remove();
}

function addAuditEntry(text, type = 'success') {
  const container = document.getElementById('audit-entries');
  if (!container) return;

  const empty = container.querySelector('.audit-empty');
  if (empty) empty.remove();

  const time = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  let cssClass = 'audit-entry-item';
  if (text.includes('ACCESS_DENIED') || text.includes('DENIED') || type === 'denied') {
    cssClass += ' denied';
  } else if (text.includes('AUTH_FAILED') || text.includes('EXPIRED') || type === 'auth-failed') {
    cssClass += ' auth-failed';
  }

  const div = document.createElement('div');
  div.className = cssClass;
  div.innerHTML = `
    <div class="audit-entry-time">${time}</div>
    <div>${text}</div>
  `;

  container.insertBefore(div, container.firstChild);

  const entries = container.querySelectorAll('.audit-entry-item');
  if (entries.length > 50) {
    entries[entries.length - 1].remove();
  }
}
