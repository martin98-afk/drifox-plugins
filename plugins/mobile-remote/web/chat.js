'use strict';
const $ = id => document.getElementById(id);
const TOKEN_KEY = 'mobile_remote_token';
let token = localStorage.getItem(TOKEN_KEY) || '';
let chosen = '', windowId = '', sessionId = '', windows = [], messages = [];
let pendingKey = '', busy = false, sending = false, generation = 0, revision = 0;
let timer, stream, connected = false;

function node(tag, text, className) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (className) el.className = className;
  return el;
}
function notify(text) {
  const box = $('toast');
  box.textContent = text;
  box.hidden = false;
  clearTimeout(notify.timeout);
  notify.timeout = setTimeout(() => { box.hidden = true; }, 3500);
}
function status(text, kind) {
  $('dot').className = kind || '';
  $('activity').textContent = text;
  $('activity').title = text;
}
async function api(path, body) {
  const issuedTo = token;
  const headers = { Authorization: 'Bearer ' + token };
  const opts = { headers, cache: 'no-store' };
  if (body !== undefined) {
    opts.method = 'POST';
    opts.body = JSON.stringify(body);
    headers['Content-Type'] = 'application/json';
  }
  let response;
  try { response = await fetch(path, opts); }
  catch { throw new Error('无法连接电脑，请检查网络和远程服务'); }
  if (response.status === 401 && issuedTo === token) {
    logout('设备凭证已失效，请重新扫码或配对。');
    throw new Error('设备需要重新配对');
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.ok) throw new Error(data.error || '请求失败（HTTP ' + response.status + '）');
  return data;
}

function renderMessages(next, reset) {
  if (!reset && JSON.stringify(messages) === JSON.stringify(next)) return;
  messages = next;
  const box = $('messages');
  const stick = reset || box.scrollHeight - box.scrollTop - box.clientHeight < 80;
  const rows = messages.map(m => {
    const role = {user:'我', assistant:'DriFox', system:'系统', tool:'工具'}[m.role] || '消息';
    const row = node('article', null, 'msg ' + m.role);
    row.append(node('div', role, 'role'), node('div', m.content));
    if (m.tool_calls?.length) row.append(node('div', '调用 ' + m.tool_calls.map(c => c.name).join('、'), 'calls'));
    return row;
  });
  if (!rows.length) rows.push(node('p', windowId ? '发一条消息，开始这段对话。' : '在电脑上打开一个 DriFox 对话窗口。', 'empty'));
  box.replaceChildren(...rows);
  if (stick) box.scrollTop = box.scrollHeight;
}
function controls() {
  $('sendBtn').hidden = busy;
  $('stopBtn').hidden = !busy;
  $('input').disabled = !sessionId;
  $('sendBtn').disabled = sending || !sessionId || !$('input').value.trim();
  $('newSessionBtn').disabled = !windowId || !sessionId;
}
function renderPending(pending, win) {
  const key = JSON.stringify([windowId, sessionId, win?.permission_id, win?.question_id, pending]);
  if (key === pendingKey) return;
  pendingKey = key;
  const target = {window_id:windowId, session_id:sessionId};
  const box = $('pending');
  box.replaceChildren();
  const perm = pending.permission;
  if (win?.permission_id && perm && Object.keys(perm).length) {
    const actions = node('div', null, 'actions');
    const toolName = perm.name || perm.tool_name || perm.function?.name || '工具';
    const details = node('details');
    details.append(node('summary', '查看调用详情'), node('pre', JSON.stringify(perm, null, 2)));
    box.append(node('h3', '允许调用「' + toolName + '」？'), details, actions);
    for (const decision of ['allow','deny']) {
      const btn = node('button', decision === 'allow' ? '允许一次' : '拒绝');
      btn.onclick = () => submitAction(btn, '/api/permission', {...target, call_id:win.permission_id, decision});
      actions.append(btn);
    }
  }
  const question = pending.question;
  if (win?.question_id && question && Object.keys(question).length) {
    const form = node('form');
    form.append(node('h3', '回答提问'));
    const questions = question.questions?.length ? question.questions : [{question:question.question || question.text || '你的回答'}];
    const fields = questions.map((q, i) => {
      const group = node('fieldset');
      const title = q.question || '问题 ' + (i + 1);
      group.append(node('legend', title));
      for (const opt of q.options || []) {
        const label = node('label');
        const choice = node('input');
        choice.type = q.multiple ? 'checkbox' : 'radio';
        choice.name = 'q' + i;
        choice.value = typeof opt === 'string' ? opt : opt.label || opt.text || '';
        label.append(choice, ' ' + choice.value);
        group.append(label);
      }
      const input = node('input');
      input.type = 'text';
      input.placeholder = '输入自己的回答';
      input.setAttribute('aria-label', title);
      input.value = question.answers?.[i] || '';
      group.append(input);
      form.append(group);
      return {group, input, title};
    });
    const btn = node('button', '提交回答', 'primary');
    form.append(btn);
    form.onsubmit = e => {
      e.preventDefault();
      const answers = fields.map(({group,input}) => [...group.querySelectorAll('input:checked')].map(c => c.value).concat(input.value.trim()).filter(Boolean).join('、'));
      if (answers.some(a => !a)) { notify('请先回答每个问题'); return; }
      const text = answers.length === 1 ? answers[0] : answers.map((a,i) => fields[i].title + '：' + a).join('\n');
      submitAction(btn, '/api/question', {...target, call_id:win.question_id, text});
    };
    box.append(form);
  }
  box.hidden = !box.childElementCount;
}

async function refresh() {
  if (!token) return;
  const request = ++revision;
  try {
    const data = await api('/api/state' + (chosen ? '?window_id=' + encodeURIComponent(chosen) : ''));
    if (request !== revision || !token) return;
    const snap = data.snapshot || {};
    const changed = windowId !== data.window_id || sessionId !== (snap.session_id || '');
    windows = data.windows || [];
    windowId = data.window_id || '';
    sessionId = snap.session_id || '';
    if (chosen && chosen !== windowId) chosen = '';
    const sel = $('winSel');
    const opts = [node('option', '跟随电脑' + (!chosen && snap.name ? ' · ' + snap.name : ''))];
    opts[0].value = '';
    for (const w of windows) {
      const option = node('option', w.title || '未命名会话');
      option.value = w.window_id;
      opts.push(option);
    }
    sel.replaceChildren(...opts);
    sel.value = chosen;
    sel.disabled = !windows.length;
    const win = windows.find(w => w.window_id === windowId);
    busy = ['thinking','streaming','tool_running'].includes(win?.state);
    renderMessages(snap.messages || [], changed || !$('messages').childElementCount);
    renderPending(data.pending || {}, win);
    controls();
    status(!win ? '等待电脑窗口' : busy ? '正在生成' : connected ? '实时连接' : '同步中', busy ? 'busy' : 'on');
  } catch (err) {
    if (request === revision && token) status(err.message, '');
  }
}

async function submitAction(button, path, body) {
  button.disabled = true;
  try {
    const data = await api(path, body);
    if (path === '/api/session/select') chosen = data.window_id || '';
    if (path.startsWith('/api/session/')) $('sheet').close();
    await refresh();
    return true;
  } catch (err) {
    notify(err.message);
    if ($('sheet').open) $('historyList').prepend(node('p', err.message));
    await refresh();
    return false;
  } finally { button.disabled = false; controls(); }
}

function handleEvent(event) {
  if (event.type === 'message' && event.window_id === windowId && event.session_id === sessionId) {
    const m = event.message;
    if (!m || !Number.isInteger(m.index)) return;
    const last = messages.at(-1)?.index ?? -1;
    if (m.index > last + 1) { refresh(); return; }
    renderMessages([...messages.filter(old => old.index !== m.index), m].sort((a,b) => a.index-b.index).slice(-60), false);
  } else if (event.type === 'windows' || event.type === 'activity' && event.event?.window_id === windowId) {
    refresh();
  }
}

async function listen(epoch) {
  // 临时公网隧道仅支持普通 HTTP，改用短请求同步。
  if (location.hostname.endsWith('.trycloudflare.com') || !window.ReadableStream) return;
  const controller = new AbortController();
  stream = controller;
  try {
    const res = await fetch('/api/events', { headers:{Authorization:'Bearer ' + token}, signal:controller.signal });
    if (!res.ok || !res.body || epoch !== generation) return;
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let chunk = '';
    connected = true;
    await refresh();
    while (epoch === generation) {
      const {done, value} = await reader.read();
      if (done) break;
      chunk += decoder.decode(value, {stream:true});
      let split;
      while ((split = chunk.indexOf('\n\n')) >= 0) {
        const packet = chunk.slice(0, split);
        chunk = chunk.slice(split + 2);
        if (packet.startsWith('data: ')) handleEvent(JSON.parse(packet.slice(6)));
      }
    }
  } catch { /* 窗口重连期间由状态轮询接管。 */ }
  finally {
    if (epoch === generation) { connected = false; stream = null; }
  }
}

function logout(message = '') {
  generation++;
  revision++;
  clearTimeout(timer);
  stream?.abort();
  stream = null;
  connected = false;
  localStorage.removeItem(TOKEN_KEY);
  token = chosen = windowId = sessionId = pendingKey = '';
  $('input').value = '';
  $('sheet').close();
  $('app').hidden = true;
  $('pair').hidden = false;
  $('pairMsg').textContent = message;
}
function enter() {
  $('pair').hidden = true;
  $('app').hidden = false;
  const epoch = ++generation;
  let retryAt = 0;
  async function tick() {
    if (epoch !== generation) return;
    if (!stream && Date.now() >= retryAt) {
      retryAt = Date.now() + 15000;
      listen(epoch);
    }
    await refresh();
    if (epoch === generation) timer = setTimeout(tick, connected ? 6000 : 1500);
  }
  tick();
}
async function pair() {
  const code = $('pairCode').value.trim();
  if (!/^\d{6}$/.test(code)) { $('pairMsg').textContent = '请输入 6 位数字'; return; }
  $('pairBtn').disabled = true;
  $('pairMsg').textContent = '正在连接电脑…';
  try {
    const data = await api('/api/pair', {code, device_name:$('pairName').value.trim() || (/iPhone/i.test(navigator.userAgent) ? 'iPhone' : '手机浏览器')});
    token = data.token;
    localStorage.setItem(TOKEN_KEY, token);
    $('pairCode').value = '';
    enter();
  } catch (err) { $('pairMsg').textContent = err.message; }
  finally { $('pairBtn').disabled = false; }
}

async function historyList() {
  const list = $('historyList');
  list.textContent = '正在读取会话…';
  try {
    const data = await api('/api/history');
    const items = data.sessions.filter(s => s.session_id).map(s => {
      const btn = node('button', s.title || '未命名会话', 'item');
      btn.append(node('small', [s.project, s.updated_at].filter(Boolean).join(' · ')));
      btn.disabled = !windowId;
      btn.onclick = () => submitAction(btn, '/api/session/select', {window_id:windowId, session_id:s.session_id});
      return btn;
    });
    list.replaceChildren(...items);
    if (!items.length) list.textContent = '暂无历史会话';
  } catch (err) { list.textContent = err.message; }
}

$('pairForm').onsubmit = e => { e.preventDefault(); pair(); };
$('winSel').onchange = e => { chosen = e.target.value; sessionId = ''; controls(); refresh(); };
$('menuBtn').onclick = () => { $('sheet').showModal(); historyList(); };
$('closeBtn').onclick = () => $('sheet').close();
$('refreshBtn').onclick = () => { refresh(); historyList(); };
$('newSessionBtn').onclick = () => submitAction($('newSessionBtn'), '/api/session/new', {window_id:windowId, session_id:sessionId});
$('logoutBtn').onclick = async () => {
  const btn = $('logoutBtn');
  btn.disabled = true;
  try { await api('/api/unpair', {}); logout('此设备已断开。'); }
  catch (err) { if (token) $('historyList').prepend(node('p', err.message)); }
  finally { btn.disabled = false; }
};
$('stopBtn').onclick = () => submitAction($('stopBtn'), '/api/interrupt', {window_id:windowId, session_id:sessionId});
$('sendBtn').onclick = async () => {
  const input = $('input');
  const draft = input.value;
  if (sending || !sessionId || !draft.trim()) return;
  sending = true;
  controls();
  try {
    await api('/api/send', {window_id:windowId, session_id:sessionId, text:draft.trim()});
    $('toast').hidden = true;
    if (input.value === draft) { input.value = ''; input.style.height = ''; }
    await refresh();
  } catch (err) { notify(err.message); await refresh(); }
  finally { sending = false; controls(); }
};
$('input').oninput = e => {
  e.target.style.height = 'auto';
  e.target.style.height = Math.min(e.target.scrollHeight,120) + 'px';
  controls();
};
$('input').onkeydown = e => {
  if (!e.isComposing && e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); $('sendBtn').click(); }
};

const invitation = new URLSearchParams(location.hash.slice(1)).get('pair');
if (invitation) history.replaceState(null, '', location.pathname + location.search);
async function openInvitation() {
  $('pairCode').value = invitation;
  if (token) {
    // 已配对设备再次扫描时复用凭证，过期的设备才交换新邀请。
    try { await api('/api/state'); enter(); return; }
    catch (err) {
      if (token) { $('pairMsg').textContent = err.message; return; }
    }
  }
  pair();
}
if (invitation && /^\d{6}$/.test(invitation)) openInvitation();
else if (token) enter();
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
