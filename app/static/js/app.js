const API = '';
let currentConversationId = null;
let voiceConversationId = null;
let voiceWs = null;
let recognition = null;
let isListening = false;

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

function toast(msg, duration = 3000) {
  const el = document.createElement('div');
  el.className = 'toast';
  el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), duration);
}

async function api(path, options = {}) {
  const resp = await fetch(API + path, options);
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw new Error(err.detail || '请求失败');
  }
  const ct = resp.headers.get('content-type') || '';
  if (ct.includes('markdown') || ct.includes('text/plain')) return resp.text();
  return resp.json();
}

function formatSize(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / 1048576).toFixed(1) + ' MB';
}

function formatDate(d) {
  return new Date(d).toLocaleString('zh-CN');
}

function statusBadge(status) {
  const map = { ready: '就绪', pending: '处理中', processing: '处理中', error: '失败' };
  const cls = { ready: 'badge-ready', pending: 'badge-pending', processing: 'badge-pending', error: 'badge-error' };
  return `<span class="badge ${cls[status] || ''}">${map[status] || status}</span>`;
}

// Navigation
$$('.nav-item').forEach(btn => {
  btn.addEventListener('click', () => {
    $$('.nav-item').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    $$('.panel').forEach(p => p.classList.remove('active'));
    $(`#panel-${btn.dataset.panel}`).classList.add('active');
    $('#page-title').textContent = btn.textContent.trim().slice(2);
    if (btn.dataset.panel === 'library') loadDocuments();
    if (btn.dataset.panel === 'history') loadConversations();
    if (btn.dataset.panel === 'home') loadHome();
  });
});

// Stats
async function loadStats() {
  try {
    const s = await api('/api/stats');
    $('#stat-docs').textContent = s.total_documents;
    $('#stat-cats').textContent = s.total_categories;
    $('#stat-convs').textContent = s.total_conversations;
    const pending = s.pending_documents || 0;
    if (pending > 0) {
      $('#stat-pending-wrap').style.display = '';
      $('#stat-pending').textContent = pending;
    } else {
      $('#stat-pending-wrap').style.display = 'none';
    }
  } catch (e) { console.error(e); }
}

let pollTimer = null;
function startPollingIfNeeded() {
  clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    await loadStats();
    const s = await api('/api/stats');
    if ((s.pending_documents || 0) === 0) {
      clearInterval(pollTimer);
      loadHome();
      if ($('#panel-library').classList.contains('active')) loadDocuments();
    }
  }, 5000);
}

// Home
async function loadHome() {
  const cats = await api('/api/categories');
  const docs = await api('/api/documents?limit=6');
  $('#category-cards').innerHTML = cats.map(c => `
    <div class="card" onclick="filterByCategory(${c.id})">
      <div class="card-icon">${c.icon}</div>
      <div class="card-title">${c.name}</div>
      <div class="card-desc">${c.description || '暂无描述'}</div>
      <div class="card-meta">${c.doc_count} 篇文档</div>
    </div>
  `).join('') || '<div class="empty-state"><div class="icon">📭</div><p>暂无分类</p></div>';

  $('#recent-docs').innerHTML = docs.length ? `
    <table class="doc-table"><thead><tr><th>标题</th><th>状态</th><th>时间</th></tr></thead>
    <tbody>${docs.map(d => `<tr><td>${d.title}</td><td>${statusBadge(d.status)}</td><td>${formatDate(d.created_at)}</td></tr>`).join('')}</tbody></table>
  ` : '<div class="empty-state"><div class="icon">📄</div><p>还没有文档，快去上传吧</p></div>';
}

function filterByCategory(catId) {
  $$('.nav-item').forEach(b => b.classList.remove('active'));
  $$('.nav-item')[2].classList.add('active');
  $$('.panel').forEach(p => p.classList.remove('active'));
  $('#panel-library').classList.add('active');
  $('#filter-category').value = catId;
  loadDocuments();
}

// Upload
const uploadZone = $('#upload-zone');
const fileInput = $('#file-input');

uploadZone.addEventListener('click', () => fileInput.click());
uploadZone.addEventListener('dragover', e => { e.preventDefault(); uploadZone.classList.add('dragover'); });
uploadZone.addEventListener('dragleave', () => uploadZone.classList.remove('dragover'));
uploadZone.addEventListener('drop', e => {
  e.preventDefault();
  uploadZone.classList.remove('dragover');
  handleFiles(e.dataTransfer.files);
});
fileInput.addEventListener('change', () => handleFiles(fileInput.files));

async function handleFiles(files) {
  const username = $('#uploader-name').value || 'anonymous';
  const progress = $('#upload-progress');
  for (const file of files) {
    progress.innerHTML += `<p>上传中: ${file.name}...</p>`;
    const fd = new FormData();
    fd.append('file', file);
    fd.append('username', username);
    try {
      const doc = await api('/api/documents/upload', { method: 'POST', body: fd });
      progress.innerHTML += `<p style="color:var(--accent)">✓ ${file.name} 上传成功，正在分类整理...</p>`;
      toast(`${file.name} 上传成功`);
    } catch (e) {
      progress.innerHTML += `<p style="color:var(--danger)">✗ ${file.name}: ${e.message}</p>`;
    }
  }
  loadStats();
  startPollingIfNeeded();
  setTimeout(loadHome, 2000);
}

// Library
async function loadDocuments() {
  const q = $('#search-input').value;
  const catId = $('#filter-category').value;
  let url = '/api/documents?limit=100';
  if (q) url += `&q=${encodeURIComponent(q)}`;
  if (catId) url += `&category_id=${catId}`;

  const cats = await api('/api/categories');
  $('#filter-category').innerHTML = '<option value="">全部分类</option>' +
    cats.map(c => `<option value="${c.id}">${c.icon} ${c.name}</option>`).join('');
  if (catId) $('#filter-category').value = catId;

  const docs = await api(url);
  const catMap = Object.fromEntries(cats.map(c => [c.id, c.name]));
  $('#doc-table-body').innerHTML = docs.length ? docs.map(d => `
    <tr>
      <td>${d.title}</td>
      <td>${catMap[d.category_id] || '-'}</td>
      <td>${statusBadge(d.status)}</td>
      <td>${formatSize(d.file_size)}</td>
      <td>${formatDate(d.created_at)}</td>
      <td><button class="btn btn-outline" style="padding:4px 10px;font-size:12px" onclick="deleteDoc(${d.id})">删除</button></td>
    </tr>
  `).join('') : '<tr><td colspan="6" style="text-align:center;color:var(--text-muted)">暂无文档</td></tr>';
}

$('#search-input').addEventListener('input', debounce(loadDocuments, 300));
$('#filter-category').addEventListener('change', loadDocuments);

async function deleteDoc(id) {
  if (!confirm('确定删除此文档？')) return;
  await api(`/api/documents/${id}`, { method: 'DELETE' });
  toast('已删除');
  loadDocuments();
  loadStats();
}

// Chat
function appendMessage(role, content, sources) {
  const div = document.createElement('div');
  div.className = `message ${role}`;
  div.textContent = content;
  if (sources && sources.length) {
    const src = document.createElement('div');
    src.className = 'sources';
    src.textContent = '参考: ' + sources.map(s => s.title).join('、');
    div.appendChild(src);
  }
  $('#chat-messages').appendChild(div);
  div.scrollIntoView({ behavior: 'smooth' });
}

async function sendChat() {
  const input = $('#chat-input');
  const msg = input.value.trim();
  if (!msg) return;
  input.value = '';
  appendMessage('user', msg);
  $('#chat-send').disabled = true;

  try {
    const resp = await api('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: msg, conversation_id: currentConversationId }),
    });
    currentConversationId = resp.conversation_id;
    appendMessage('assistant', resp.reply, resp.sources);
    loadStats();
  } catch (e) {
    appendMessage('assistant', '抱歉，出现了错误: ' + e.message);
  }
  $('#chat-send').disabled = false;
}

$('#chat-send').addEventListener('click', sendChat);
$('#chat-input').addEventListener('keydown', e => { if (e.key === 'Enter') sendChat(); });

$('#chat-export').addEventListener('click', async () => {
  if (!currentConversationId) { toast('暂无对话可导出'); return; }
  window.open(`/api/chat/conversations/${currentConversationId}/export`, '_blank');
});

// Voice
function initSpeechRecognition() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) {
    $('#voice-status').textContent = '当前浏览器不支持语音识别，请使用 Chrome';
    return null;
  }
  const r = new SR();
  r.lang = 'zh-CN';
  r.continuous = false;
  r.interimResults = true;
  return r;
}

function connectVoiceWs() {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  voiceWs = new WebSocket(`${proto}//${location.host}/ws/voice`);
  voiceWs.onmessage = (e) => {
    const data = JSON.parse(e.data);
    if (data.type === 'connected') {
      voiceConversationId = data.conversation_id;
    }
    if (data.type === 'listening_done') {
      appendVoiceText('用户', data.text);
    }
    if (data.type === 'response') {
      appendVoiceText('助手', data.text);
      speak(data.text);
      voiceConversationId = data.conversation_id;
    }
    if (data.type === 'error') {
      toast('语音服务错误: ' + data.message);
    }
  };
  voiceWs.onclose = () => { voiceWs = null; };
}

function appendVoiceText(role, text) {
  const el = $('#voice-transcript');
  el.innerHTML += `<p><strong>${role}:</strong> ${text}</p>`;
  el.scrollTop = el.scrollHeight;
}

function speak(text) {
  if ('speechSynthesis' in window) {
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'zh-CN';
    speechSynthesis.speak(u);
  }
}

$('#voice-btn').addEventListener('click', () => {
  if (!recognition) recognition = initSpeechRecognition();
  if (!recognition) return;

  if (isListening) {
    recognition.stop();
    return;
  }

  if (!voiceWs || voiceWs.readyState !== WebSocket.OPEN) connectVoiceWs();

  isListening = true;
  $('#voice-btn').classList.add('listening');
  $('#voice-status').textContent = '正在聆听...';

  recognition.onresult = (e) => {
    const text = Array.from(e.results).map(r => r[0].transcript).join('');
    if (e.results[e.results.length - 1].isFinal) {
      isListening = false;
      $('#voice-btn').classList.remove('listening');
      $('#voice-status').textContent = '正在思考...';
      if (voiceWs && voiceWs.readyState === WebSocket.OPEN) {
        voiceWs.send(JSON.stringify({ type: 'text', text }));
      }
      setTimeout(() => { $('#voice-status').textContent = '点击开始说话'; }, 1000);
    }
  };

  recognition.onerror = () => {
    isListening = false;
    $('#voice-btn').classList.remove('listening');
    $('#voice-status').textContent = '识别失败，请重试';
  };

  recognition.onend = () => {
    isListening = false;
    $('#voice-btn').classList.remove('listening');
  };

  recognition.start();
});

$('#voice-export').addEventListener('click', () => {
  if (!voiceConversationId) { toast('暂无语音对话可导出'); return; }
  window.open(`/api/chat/conversations/${voiceConversationId}/export`, '_blank');
});

// Conversations
async function loadConversations() {
  const convs = await api('/api/chat/conversations');
  $('#conv-list').innerHTML = convs.length ? convs.map(c => `
    <div class="conv-item">
      <div>
        <strong>${c.title}</strong>
        <div style="font-size:12px;color:var(--text-muted)">${c.mode === 'voice' ? '🎙️ 语音' : '💬 文字'} · ${c.message_count} 条消息 · ${formatDate(c.updated_at)}</div>
      </div>
      <div style="display:flex;gap:8px">
        <button class="btn btn-outline" style="padding:6px 12px;font-size:12px" onclick="loadConv(${c.id})">查看</button>
        <button class="btn btn-outline" style="padding:6px 12px;font-size:12px" onclick="window.open('/api/chat/conversations/${c.id}/export')">导出</button>
        <button class="btn btn-danger" style="padding:6px 12px;font-size:12px" onclick="deleteConv(${c.id})">删除</button>
      </div>
    </div>
  `).join('') : '<div class="empty-state"><div class="icon">💬</div><p>暂无对话记录</p></div>';
}

async function loadConv(id) {
  $$('.nav-item').forEach(b => b.classList.remove('active'));
  $$('.nav-item')[3].classList.add('active');
  $$('.panel').forEach(p => p.classList.remove('active'));
  $('#panel-chat').classList.add('active');
  currentConversationId = id;
  const msgs = await api(`/api/chat/conversations/${id}/messages`);
  $('#chat-messages').innerHTML = '';
  msgs.forEach(m => {
    let sources = [];
    try { sources = JSON.parse(m.sources); } catch {}
    appendMessage(m.role, m.content, sources);
  });
}

async function deleteConv(id) {
  if (!confirm('确定删除此对话？')) return;
  await api(`/api/chat/conversations/${id}`, { method: 'DELETE' });
  toast('已删除');
  loadConversations();
  loadStats();
}

function debounce(fn, ms) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

// Init
loadStats();
loadHome();
checkSystemStatus();

async function checkSystemStatus() {
  try {
    const h = await api('/api/health');
    if (h.llm === 'not_configured') {
      $('#llm-warning').style.display = 'block';
    }
  } catch {}
}
