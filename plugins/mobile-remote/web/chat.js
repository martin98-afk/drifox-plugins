'use strict';
const $ = id => document.getElementById(id);
const TOKEN_KEY = 'mobile_remote_token';
let token = '';
try { token = localStorage.getItem(TOKEN_KEY) || ''; } catch { /* 隐私模式下仅保留在内存。 */ }
let chosen = '', windowId = '', sessionId = '', windows = [], messages = [];
let leftEdge = null;
let pendingKey = '', busy = false, sending = false, generation = 0, revision = 0;
let timer, stream, connected = false, switching = false, online = false;
const DRAFTS_KEY = 'mobile_remote_drafts';
let drafts = new Map();
const fileDrafts = new Map();
let pickerSession = '';
try { drafts = new Map(JSON.parse(sessionStorage.getItem(DRAFTS_KEY) || '[]')); } catch { /* 当前标签内保留草稿。 */ }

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
// 操作结果留在发起操作的会话选择面板。面板关掉后丢弃迟到的反馈。
let sheetRevision = 0;
function sheetStatus(message = '') {
  const box = $('sheetStatus');
  box.textContent = message;
  box.hidden = !message;
  if (message && $('sheet').open) box.scrollIntoView({block:'nearest'});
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

function appendReply(container, text) {
  // 只构建文本节点，代码块和内联标记均不解析 HTML。
  const fence = String.fromCharCode(96).repeat(3);
  let code = null;
  for (const line of String(text || '').split('\n')) {
    if (line.trimStart().startsWith(fence)) {
      if (code) { code = null; continue; }
      const pre = node('pre');
      code = node('code');
      pre.append(code);
      container.append(pre);
    } else if (code) {
      code.append(document.createTextNode(line + '\n'));
    } else {
      const heading = line.match(/^#{1,6}\s+(.+)$/);
      const item = line.match(/^[-*]\s+(.+)$/);
      const paragraph = node(heading ? 'h3' : 'div', null, item ? 'bullet' : '');
      const value = heading?.[1] || item?.[1] || line;
      for (const part of value.split(/(\*\*[^*]+\*\*|\x60[^\x60]+\x60)/g)) {
        if (part.startsWith('**') && part.endsWith('**')) paragraph.append(node('strong', part.slice(2,-2)));
        else if (/^\x60.+\x60$/.test(part)) paragraph.append(node('code', part.slice(1,-1)));
        else paragraph.append(document.createTextNode(part));
      }
      if (!line) paragraph.classList.add('paragraph-break');
      container.append(paragraph);
    }
  }
}

function messageRow(m) {
  const role = {user:'我', assistant:'DriFox', system:'系统', tool:'工具'}[m.role] || '消息';
  const row = node('article', null, 'msg ' + m.role);
  if (m.role === 'tool' || m.role === 'system') {
    const detail = node('details');
    detail.append(node('summary', m.name || role + '记录'), node('pre', m.content));
    row.append(detail);
  } else {
    row.append(node('div', role, 'role'));
    const body = node('div', null, 'message-body');
    if (m.role === 'assistant') appendReply(body, m.content);
    else body.textContent = m.content || '';
    row.append(body);
  }
  if (m.tool_calls?.length) {
    const detail = node('details', null, 'calls');
    detail.append(node('summary', '调用 ' + m.tool_calls.map(c => c.name).join('、')));
    for (const c of m.tool_calls) detail.append(node('pre', c.arguments));
    row.append(detail);
  }
  return row;
}

function renderMessages(next, reset) {
  const box = $('messages');
  const stick = reset || box.scrollHeight - box.scrollTop - box.clientHeight < 80;
  const list = $('messageRows');
  if (reset) { list.replaceChildren(); messages = []; }
  const rows = new Map(Array.from(list.children, row => [row.dataset.index, row]));
  for (const [position,m] of next.entries()) {
    const key = String(m.index);
    const old = rows.get(key);
    const signature = JSON.stringify(m);
    if (old?.messageSignature !== signature) {
      const row = messageRow(m);
      row.dataset.index = key;
      row.messageSignature = signature;
      if (old) {
        if (old.querySelector('details[open]') && row.querySelector('details')) row.querySelector('details').open = true;
        old.replaceWith(row);
      } else {
        const following = list.children[position];
        list.insertBefore(row, following || null);
      }
    }
    rows.delete(key);
  }
  if (!next.length && rows.has('empty')) rows.delete('empty');
  for (const row of rows.values()) row.remove();
  if (!next.length && !list.childElementCount) {
    const empty = node('p', windowId ? '发一条消息，开始这段对话。' : '在电脑上打开一个 DriFox 对话窗口。', 'empty');
    empty.dataset.index = 'empty';
    list.append(empty);
  }
  messages = next;
  $('earlierBtn').hidden = !(next[0]?.index > 0);
  if (stick) box.scrollTop = box.scrollHeight;
  syncJump();
}
function syncJump() {
  const box = $('messages');
  $('jumpBtn').hidden = box.scrollHeight - box.scrollTop - box.clientHeight < 100;
}
function fitInput() {
  const el = $('input');
  el.style.height = 'auto';
  el.style.height = Math.min(el.scrollHeight, 120) + 'px';
}
function saveDraft(id, text) {
  if (!id) return;
  if (text) drafts.set(id, text);
  else drafts.delete(id);
  try { sessionStorage.setItem(DRAFTS_KEY, JSON.stringify(Array.from(drafts))); } catch { /* 内存草稿仍可用。 */ }
}

function controls() {
  $('sendBtn').hidden = busy;
  $('stopBtn').hidden = !busy;
  $('input').disabled = switching || !sessionId;
  $('modelBtn').disabled = switching || !online || !windowId || !sessionId;
  $('attachBtn').disabled = switching || sending || !sessionId;
  $('sendBtn').textContent = sending ? '发送中…' : '发送';
  $('sendBtn').disabled = !online || switching || sending || !sessionId || !($('input').value.trim() || fileDrafts.get(sessionId)?.length);
  $('stopBtn').disabled = switching || !online;
  $('newSessionBtn').disabled = switching || !online || !windowId || !sessionId;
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
    const data = await api('/api/state' + (chosen ? '?session_id=' + encodeURIComponent(chosen) : ''));
    if (request !== revision || !token) return;
    const snap = data.snapshot || {};
    const changed = windowId !== data.window_id || sessionId !== (snap.session_id || data.session_id || '');
    const nextWindows = data.windows || [];
    const previousOptions = windows.map(w => [w.session_id,w.title]);
    windows = nextWindows;
    windowId = data.window_id || '';
    sessionId = snap.session_id || data.session_id || '';
    online = true;
    $('offline').hidden = true;
    switching = false;
    if (changed && $('modelSheet').open) $('modelSheet').close();
    $('currentProject').textContent = snap.project || (windowId ? '项目名暂不可用' : '等待电脑窗口');
    if (changed) { $('input').value = drafts.get(sessionId) || ''; fitInput(); renderFiles(); }
    if (chosen && chosen !== sessionId) chosen = '';
    const sel = $('winSel');
    const opts = [node('option', '跟随电脑' + (!chosen && snap.name ? ' · ' + snap.name : ''))];
    opts[0].value = '';
    for (const w of windows) {
      const option = node('option', w.title || '未命名会话');
      option.value = w.session_id;
      opts.push(option);
    }
    if (!sel.length || sel.options[0].text !== opts[0].textContent ||
        JSON.stringify(previousOptions) !== JSON.stringify(windows.map(w => [w.session_id,w.title]))) {
      sel.replaceChildren(...opts);
    }
    sel.value = chosen;
    sel.disabled = !windows.length;
    const win = windows.find(w => w.session_id === sessionId);
    busy = ['thinking','streaming','tool_running'].includes(win?.state);
    if (changed) leftEdge = null;
    const older = leftEdge === null ? [] : messages.filter(m => m.index >= leftEdge && m.index < snap.offset);
    const tail = snap.messages || [];
    if (older.length && tail.length && older.at(-1).index + 1 !== tail[0].index) {
      leftEdge = null;
      renderMessages(tail, true);
    } else renderMessages([...older,...tail], changed);
    renderPending(data.pending || {}, win);
    controls();
    status(!win ? '等待电脑窗口' : win.permission_id ? '等待授权' : win.question_id ? '等待回答' : busy ? '正在生成' : connected ? '实时连接' : '已连接', busy ? 'busy' : 'on');
  } catch (err) {
    if (request === revision && token) {
      online = false;
      $('offline').hidden = false;
      status('离线', '');
      $('activity').title = err.message;
      controls();
    }
  }
}

async function submitAction(button, path, body) {
  const fromSheet = $('sheet').contains(button);
  const revision = sheetRevision;
  button.disabled = true;
  try {
    const data = await api(path, body);
    if (path === '/api/session/select') chosen = data.session_id || '';
    if (path.startsWith('/api/session/')) {
      if (path === '/api/session/new' && body.project) chosen = '';
      if (revision === sheetRevision && $('sheet').open) $('sheet').close();
    }
    await refresh();
    return true;
  } catch (err) {
    if (fromSheet) {
      if (revision === sheetRevision && $('sheet').open) sheetStatus(err.message);
    } else notify(err.message);
    await refresh();
    return false;
  } finally { button.disabled = false; controls(); }
}

function handleEvent(event) {
  if (event.type === 'message' && event.session_id === sessionId) {
    const m = event.message;
    if (!m || !Number.isInteger(m.index)) return;
    const last = messages.at(-1)?.index ?? -1;
    if (m.index < last && !messages.some(row => row.index === m.index)) return;
    if (m.index > last + 1) { refresh(); return; }
    const next = [...messages.filter(old => old.index !== m.index), m].sort((a,b) => a.index-b.index);
    renderMessages(leftEdge === null ? next.slice(-60) : next, false);
  } else if (event.type === 'windows' || event.type === 'activity' && event.event?.session_id === sessionId) {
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
  try { localStorage.removeItem(TOKEN_KEY); } catch { /* 存储受限，仍清理内存。 */ }
  online = false;
  $('offline').hidden = true;
  token = chosen = windowId = sessionId = pendingKey = '';
  drafts.clear();
  fileDrafts.clear();
  pickerSession = '';
  $('files').value = '';
  renderFiles();
  try { sessionStorage.removeItem(DRAFTS_KEY); } catch { /* 草稿已从内存清除。 */ }
  $('input').value = '';
  $('sheet').close();
  $('modelSheet').close();
  $('historyList').replaceChildren();
  $('historySearch').value = '';
  $('projectSel').replaceChildren(new Option('全部项目', ''));
  $('pending').replaceChildren();
  $('messageRows').replaceChildren();
  leftEdge = null;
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
function updateCode() {
  const field = $('pairCode');
  const code = field.value.replace(/[０-９]/g, c => String(c.charCodeAt(0) - 0xff10)).replace(/[\s-]/g, '');
  if (code !== field.value) field.value = code;
  $('pairCount').textContent = /^\d{0,6}$/.test(code) ? code.length + ' / 6' : '需要 6 位数字';
  field.removeAttribute('aria-invalid');
  $('pairMsg').textContent = '';
  return code;
}
$('pairCode').oninput = event => { if (!event.isComposing) updateCode(); };
$('pairCode').oncompositionend = updateCode;

async function pair() {
  const field = $('pairCode');
  if ($('pairBtn').disabled) return;
  const code = updateCode();
  if (!/^\d{6}$/.test(code)) {
    $('pairMsg').textContent = '请输入完整的 6 位数字配对码。';
    field.setAttribute('aria-invalid', 'true');
    field.focus();
    return;
  }
  $('pairBtn').disabled = field.readOnly = $('pairName').readOnly = true;
  $('pairBtn').textContent = '正在连接电脑…';
  try {
    const data = await api('/api/pair', {code, device_name:$('pairName').value.trim() || (/iPhone/i.test(navigator.userAgent) ? 'iPhone' : '手机浏览器')});
    token = data.token;
    try { localStorage.setItem(TOKEN_KEY, token); }
    catch { notify('浏览器限制了存储，刷新后需重新配对'); }
    field.value = '';
    updateCode();
    enter();
  } catch (err) {
    const expired = err.message.includes('配对码');
    $('pairMsg').textContent = expired ? err.message + '。请在电脑上点「重新生成」后再输入。' : err.message;
    if (expired) {
      field.setAttribute('aria-invalid', 'true');
      field.select();
    }
  } finally {
    $('pairBtn').disabled = field.readOnly = $('pairName').readOnly = false;
    $('pairBtn').textContent = '连接 DriFox';
  }
}

let libraryRequest = 0, projectRequest = 0, historyCount = 0, searchTimer;
async function loadProjects() {
  const request = ++projectRequest;
  const selected = $('projectSel').value;
  try {
    const data = await api('/api/projects');
    if (request !== projectRequest || !$('sheet').open) return;
    $('projectSel').replaceChildren(new Option('全部项目', ''), ...data.projects.map(p => new Option(p,p)));
    if (data.projects.includes(selected)) $('projectSel').value = selected;
    updateNewLabel();
  } catch (err) { if (request === projectRequest && $('sheet').open) sheetStatus(err.message); }
}
function updateNewLabel() {
  const project = $('projectSel').value;
  $('newSessionBtn').textContent = project ? '在此项目新建' : '在当前窗口新建';
}
async function historyList(append = false) {
  clearTimeout(searchTimer);
  const request = ++libraryRequest;
  sheetStatus();
  const list = $('historyList');
  if (!append) { list.textContent = '正在读取会话…'; historyCount = 0; }
  $('moreBtn').hidden = true;
  const params = new URLSearchParams({project:$('projectSel').value, q:$('historySearch').value, offset:historyCount});
  try {
    const data = await api('/api/history?' + params);
    if (request !== libraryRequest || !$('sheet').open) return;
    if (!append) list.replaceChildren();
    for (const s of data.sessions) {
      const btn = node('button', null, 'item');
      btn.append(node('span', s.title || '未命名会话'), node('small', [s.project, s.updated_at].filter(Boolean).join(' · ')));
      if (s.session_id === sessionId) btn.setAttribute('aria-current', 'page');
      btn.disabled = !windowId;
      btn.onclick = () => submitAction(btn, '/api/session/select', {window_id:windowId, session_id:s.session_id});
      list.append(btn);
    }
    historyCount += data.sessions.length;
    $('moreBtn').hidden = !data.more;
    if (!historyCount) list.textContent = $('historySearch').value ? '没有匹配的会话，试试其他标题。' :
      $('projectSel').value ? '这个项目还没有历史会话。' : '暂无历史会话。';
  } catch (err) {
    if (request !== libraryRequest || !$('sheet').open) return;
    if (append) { $('moreBtn').hidden = false; sheetStatus(err.message); }
    else list.textContent = err.message;
  }
}

let modelRequest = 0, modelTarget = null;
async function loadModels(provider = '') {
  const request = ++modelRequest;
  const target = modelTarget;
  const sel = $('modelSel');
  sel.replaceChildren();
  sel.disabled = $('modelApply').disabled = true;
  $('modelStatus').textContent = '正在读取电脑上的模型…';
  try {
    const data = await api('/api/models?' + new URLSearchParams({...target, provider}));
    if (request !== modelRequest || modelTarget !== target || !$('modelSheet').open) return;
    $('providerSel').replaceChildren(...data.providers.map(p => new Option(p.label,p.id)));
    $('providerSel').value = data.provider;
    sel.replaceChildren(new Option('选择模型',''), ...data.models.map(name => new Option(name,name)));
    sel.value = data.current;
    sel.disabled = !data.models.length;
    $('modelApply').disabled = !sel.value;
    $('modelStatus').textContent = !data.models.length ? '此服务商没有可用的聊天模型，请检查桌面配置。' :
      data.current ? '当前模型 · ' + data.current : '请选择下一次回复使用的模型。';
    if (!data.providers.length) $('modelStatus').textContent = '请先在电脑端配置聊天服务商和模型。';
  } catch (err) {
    if (request === modelRequest && modelTarget === target) $('modelStatus').textContent = err.message;
  }
}
$('modelBtn').onclick = () => {
  modelTarget = {window_id:windowId, session_id:sessionId};
  $('providerSel').replaceChildren();
  $('modelSheet').showModal();
  loadModels();
};
$('providerSel').onchange = e => loadModels(e.target.value);
$('modelSel').onchange = e => { $('modelApply').disabled = !e.target.value; };
$('modelClose').onclick = () => $('modelSheet').close();
$('modelSheet').onclose = () => { modelRequest++; modelTarget = null; };
$('modelApply').onclick = async () => {
  const target = modelTarget;
  if (!target || target.window_id !== windowId || target.session_id !== sessionId) return;
  $('modelApply').disabled = $('providerSel').disabled = $('modelSel').disabled = true;
  try {
    const data = await api('/api/model', {...target, provider:$('providerSel').value, model:$('modelSel').value});
    if (target !== modelTarget) return;
    $('modelSheet').close();
    notify('下一次回复使用 ' + data.model);
  } catch (err) {
    if (target === modelTarget) $('modelStatus').textContent = err.message;
  } finally {
    $('providerSel').disabled = false;
    if (target === modelTarget) $('modelSel').disabled = $('modelApply').disabled = false;
  }
};

$('pairForm').onsubmit = e => { e.preventDefault(); pair(); };
$('winSel').onchange = e => { chosen = e.target.value; switching = true; controls(); refresh(); };
$('menuBtn').onclick = () => { sheetRevision++; $('sheet').showModal(); loadProjects(); historyList(); };
$('closeBtn').onclick = () => $('sheet').close();
$('refreshBtn').onclick = () => { refresh(); loadProjects(); historyList(); };
$('projectSel').onchange = () => { projectRequest++; updateNewLabel(); historyList(); };
$('historySearch').oninput = () => {
  libraryRequest++;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(historyList, 180);
};
$('moreBtn').onclick = () => historyList(true);
$('earlierBtn').onclick = async () => {
  const button = $('earlierBtn');
  const target = sessionId;
  const before = messages[0]?.index;
  const box = $('messages');
  button.disabled = true;
  try {
    const params = new URLSearchParams({window_id:windowId, session_id:target, before});
    const page = await api('/api/messages?' + params);
    if (target !== sessionId || messages[0]?.index !== before || !page.messages.length) return;
    const anchor = $('messageRows').firstElementChild;
    const top = anchor.getBoundingClientRect().top;
    leftEdge = page.messages[0].index;
    renderMessages([...page.messages,...messages], false);
    box.scrollTop += anchor.getBoundingClientRect().top - top;
    syncJump();
  } catch (err) { notify(err.message); }
  finally { button.disabled = false; }
};
$('messages').onscroll = syncJump;
$('jumpBtn').onclick = () => { $('messages').scrollTop = $('messages').scrollHeight; };
$('sheet').addEventListener('close', () => { sheetRevision++; sheetStatus(); libraryRequest++; projectRequest++; clearTimeout(searchTimer); });
$('retryBtn').onclick = async () => {
  $('retryBtn').disabled = true;
  try { await refresh(); } finally { $('retryBtn').disabled = false; }
};
window.addEventListener('online', refresh);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
$('newSessionBtn').onclick = () => submitAction($('newSessionBtn'), '/api/session/new', {window_id:windowId, session_id:sessionId, project:$('projectSel').value});
$('logoutBtn').onclick = async () => {
  const btn = $('logoutBtn');
  const revision = sheetRevision;
  btn.disabled = true;
  try { await api('/api/unpair', {}); logout('此设备已断开。'); }
  catch (err) { if (token && revision === sheetRevision && $('sheet').open) sheetStatus(err.message); }
  finally { btn.disabled = false; }
};
$('stopBtn').onclick = () => submitAction($('stopBtn'), '/api/interrupt', {window_id:windowId, session_id:sessionId});
function renderFiles() {
  const list = $('fileList');
  const files = fileDrafts.get(sessionId) || [];
  list.replaceChildren(...files.map((file, index) => {
    const item = node('li');
    const remove = node('button', '×');
    remove.setAttribute('aria-label', '移除 ' + file.name);
    remove.disabled = sending;
    remove.onclick = () => {
      files.splice(index, 1);
      if (!files.length) fileDrafts.delete(sessionId);
      renderFiles();
      controls();
    };
    item.append(node('span', file.name), remove);
    return item;
  }));
  list.hidden = !files.length;
}
$('attachBtn').onclick = () => { pickerSession = sessionId; $('files').click(); };
$('files').onchange = e => {
  const selected = [...e.target.files];
  e.target.value = '';
  if (!selected.length) return;
  if (pickerSession !== sessionId || !sessionId) { notify('会话已切换，请重新选择附件'); return; }
  const files = [...(fileDrafts.get(sessionId) || []), ...selected];
  if (files.length > 8 || files.reduce((sum, file) => sum + file.size, 0) > 16 * 1024 * 1024) {
    notify('每条消息最多 8 个附件，合计不超过 16 MiB');
    return;
  }
  fileDrafts.set(sessionId, files);
  renderFiles();
  controls();
};
function encodeFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({name:file.name, data:reader.result.split(',')[1]});
    reader.onerror = () => reject(new Error('无法读取 ' + file.name + '，请重新选择'));
    reader.readAsDataURL(file);
  });
}
$('sendBtn').onclick = async () => {
  const input = $('input');
  const draft = input.value;
  const target = sessionId;
  const body = {window_id:windowId, session_id:target, text:draft.trim()};
  const files = fileDrafts.get(target);
  const epoch = generation;
  if (sending || !sessionId || !(draft.trim() || files?.length)) return;
  sending = true;
  renderFiles();
  controls();
  try {
    if (files?.length) body.files = await Promise.all(files.map(encodeFile));
    if (epoch !== generation) return;
    await api(body.files ? '/api/send-files' : '/api/send', body);
    if (epoch !== generation) return;
    fileDrafts.delete(target);
    $('toast').hidden = true;
    if (drafts.get(target) === draft) saveDraft(target, '');
    if (target === sessionId && input.value === draft) { input.value = ''; fitInput(); }
    await refresh();
  } catch (err) { notify(err.message); await refresh(); }
  finally { sending = false; renderFiles(); controls(); }
};
$('input').oninput = e => {
  saveDraft(sessionId, e.target.value);
  fitInput();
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
