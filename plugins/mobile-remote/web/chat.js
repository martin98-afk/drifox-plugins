'use strict';
const $ = id => document.getElementById(id);
const TOKEN_KEY = 'mobile_remote_token';
let token = '';
try { token = localStorage.getItem(TOKEN_KEY) || ''; } catch { /* 隐私模式下仅保留在内存。 */ }
let chosen = '', windowId = '', sessionId = '', windows = [], messages = [];
let leftEdge = null;
let pendingKey = '', runId = '', busy = false, sending = false, generation = 0, revision = 0;
let timer, stream, connected = false, switching = false, online = false;
let stateTag = '', statePath = '', reading = null, queued = false, failures = 0;
let displayFailed = false;
const actionsPending = new Set();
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
async function api(path, body, version = '', controller = new AbortController()) {
  const issuedTo = token;
  const headers = { Authorization: 'Bearer ' + token };
  const isState = path.startsWith('/api/state');
  if (isState) headers['X-DriFox-State'] = version || 'initial';
  const opts = { headers, cache: 'no-store' };
  if (body !== undefined) {
    opts.method = 'POST';
    opts.body = JSON.stringify(body);
    headers['Content-Type'] = 'application/json';
  }
  opts.signal = controller.signal;
  const timeout = setTimeout(() => controller.abort(), path === '/api/send-files' ? 120000 :
    path.startsWith('/api/live?') ? 20000 : body ? 30000 : isState ? 18000 : 12000);
  try {
    const response = await fetch(path, opts);
    if (response.status === 401 && issuedTo && issuedTo === token) {
      logout('设备凭证已失效，请重新扫码或配对。');
      throw new Error('设备需要重新配对');
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.ok) {
      const error = new Error(data.error || '请求失败（HTTP ' + response.status + '）');
      error.status = response.status;
      error.delay = data.retry_after;
      throw error;
    }
    if (isState) {
      const stamp = response.headers.get('X-DriFox-State') || '';
      if (data.unchanged && version && version === stamp) return null;
      if (!data.snapshot || !Array.isArray(data.windows)) throw new Error('状态信息不完整，请重试');
      data.stamp = stamp;
    }
    return data;
  } catch (err) {
    if (err.name !== 'AbortError' && !(err instanceof TypeError)) throw err;
    if (path.startsWith('/api/send') || path === '/api/steer') throw new Error('未收到发送确认，请先核对会话再重发，草稿已保留。');
    throw new Error(controller.signal.aborted ? '连接超时，请检查电脑和隧道状态' : '无法连接电脑，请检查网络和远程服务');
  } finally { clearTimeout(timeout); }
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
    const label = node('div', role, 'role');
    if (m.role === 'assistant' && m.content && navigator.clipboard) {
      const copy = node('button', '复制', 'copy');
      copy.setAttribute('aria-label', '复制回复');
      copy.onclick = async () => {
        try { await navigator.clipboard.writeText(m.content); notify('已复制回复'); }
        catch { notify('浏览器未允许复制，请长按文字选择'); }
      };
      label.append(copy);
    }
    row.append(label);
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
  if (output) paintOutput();
  $('earlierBtn').hidden = !(next[0]?.index > 0);
  if (stick) box.scrollTop = box.scrollHeight;
  syncJump();
}
// 临时隧道与普通 HTTPS 共用增量通道，断线按会话重新取基线。
let output = null;
function clearOutput() {
  output?.controller.abort();
  output = null;
  $('live').hidden = true;
  $('liveText').replaceChildren();
}
function paintOutput() {
  const box = $('messages');
  const stick = box.scrollHeight - box.scrollTop - box.clientHeight < 90;
  let text = output.text;
  // 工具执行前的文字可能已经写入消息列表，按本轮已显示的正文去掉重叠部分。
  let user = messages.length - 1;
  while (user >= 0 && messages[user].role !== 'user') user--;
  for (const m of messages.slice(user + 1)) {
    if (m.role === 'assistant' && m.content && text.startsWith(m.content)) text = text.slice(m.content.length);
  }
  $('live').hidden = !text;
  if (output.painted !== text) {
    output.painted = text;
    $('liveText').replaceChildren();
    appendReply($('liveText'), text);
  }
  if (stick) box.scrollTop = box.scrollHeight;
  syncJump();
}
async function followOutput() {
  if (output || document.hidden || !token || !sessionId) return;
  const current = output = {sid:sessionId, text:'', controller:new AbortController()};
  let cursor = '', offset = 0;
  try {
    while (current === output && !document.hidden) {
      const params = new URLSearchParams({session_id:current.sid, cursor, offset});
      const part = await api('/api/live?' + params, undefined, '', current.controller);
      if (current !== output || current.sid !== sessionId) return;
      if (!part.running) {
        stateTag = '';
        await refresh();
        break;
      }
      if (part.append && cursor === part.cursor) current.text += part.text;
      else current.text = part.text;
      cursor = part.cursor;
      offset = part.offset;
      paintOutput();
    }
  } catch {
    if (current === output) stateTag = '';
  } finally {
    if (current === output) { clearOutput(); stateTag = ''; }
  }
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
  $('running').hidden = !busy;
  $('steerBtn').disabled = !busy || sending || switching || !online || !$('input').value.trim() || Boolean(fileDrafts.get(sessionId)?.length);
  $('workBtn').disabled = switching || !sessionId;
  const waiting = !$('pending').hidden && Boolean($('pending').querySelector('form,.actions'));
  $('input').placeholder = waiting ? '请先处理上方请求' : busy ? '补充或排队…' : '发消息…';
  $('input').disabled = switching || !sessionId;
  $('modelBtn').disabled = switching || !online || !windowId || !sessionId;
  $('attachBtn').disabled = switching || sending || !sessionId;
  $('sendBtn').textContent = sending ? '发送中' : busy ? '排队' : '发送';
  $('sendBtn').disabled = waiting || !online || switching || sending || !sessionId || !($('input').value.trim() || fileDrafts.get(sessionId)?.length);
  $('stopBtn').disabled = switching || !online || actionsPending.has('/api/interrupt');
  $('newSessionBtn').disabled = switching || !online || !windowId || !sessionId || actionsPending.has('session');
  for (const button of $('pending').querySelectorAll('button')) button.disabled = !online || switching || actionsPending.has('pending');
  $('offline').hidden = !displayFailed && (online || !failures);
}
const answerDrafts = new Map();
function renderPending(pending, win) {
  const key = JSON.stringify([windowId, sessionId, win?.request_id, win?.permission_id, win?.question_id,
    pending.permission, pending.question?.questions, pending.question?.question, pending.unavailable, pending.background]);
  if (key === pendingKey) return;
  pendingKey = key;
  const target = {window_id:windowId, session_id:sessionId, request_id:win?.request_id || ''};
  const box = $('pending');
  box.replaceChildren();
  const perm = pending.permission;
  if (win?.permission_id && perm && Object.keys(perm).length) {
    const actions = node('div', null, 'actions');
    const toolName = perm.name || perm.tool_name || perm.function?.name || '工具';
    const details = node('details');
    details.append(node('summary', '查看调用详情'), node('pre', JSON.stringify(perm, null, 2)));
    const args = perm.arguments || perm.function?.arguments || {};
    const command = args.command || args.cmd || args.file_path || args.filePath || args.path;
    box.append(node('h3', '允许调用「' + toolName + '」？'));
    if (perm.workdir) box.append(node('small', '工作目录 · ' + perm.workdir));
    if (command) box.append(node('pre', String(command), 'preview'));
    else details.open = true;
    box.append(details, actions);
    for (const decision of ['allow','deny']) {
      const btn = node('button', decision === 'allow' ? '允许一次' : '拒绝');
      btn.onclick = () => submitAction(btn, '/api/permission', {...target, call_id:win.permission_id, decision});
      actions.append(btn);
    }
  }
  const question = pending.question;
  if (win?.question_id && question && Object.keys(question).length) {
    const form = node('form');
    const draftId = JSON.stringify([sessionId,target.request_id,win.question_id]);
    const answers = answerDrafts.get(draftId) || [];
    form.append(node('h3', '回答提问'));
    const questions = Array.isArray(question.questions) && question.questions.length ? question.questions :
      [{question:question.question || question.text || '你的回答', options:question.options, multiple:question.multiple}];
    const fields = questions.map((q, i) => {
      const group = node('fieldset');
      q = typeof q === 'string' ? {question:q} : q || {};
      const title = q.question || q.text || q.title || '问题 ' + (i + 1);
      group.append(node('legend', title));
      for (const opt of Array.isArray(q.options) ? q.options.filter(Boolean) : []) {
        const label = node('label');
        const choice = node('input');
        choice.type = q.multiple ? 'checkbox' : 'radio';
        choice.name = 'q' + i;
        choice.value = typeof opt === 'string' ? opt : opt.label || opt.text || '';
        choice.checked = Boolean(answers[i]?.selected.includes(choice.value));
        label.append(choice, ' ' + choice.value);
        if (opt.description) label.append(node('small', opt.description));
        group.append(label);
      }
      const input = node('input');
      input.type = 'text';
      input.placeholder = '输入自己的回答';
      input.setAttribute('aria-label', title);
      input.value = answers[i]?.text ?? question.answers?.[i] ?? '';
      group.append(input);
      form.append(group);
      return {group, input, title};
    });
    form.oninput = () => {
      if (answerDrafts.size >= 24 && !answerDrafts.has(draftId)) answerDrafts.delete(answerDrafts.keys().next().value);
      answerDrafts.set(draftId, fields.map(({group,input}) => ({
        selected:[...group.querySelectorAll('input:checked')].map(c => c.value), text:input.value
      })));
    };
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
  if (pending.unavailable === 'focus' || pending.background) {
    const focus = node('button','在电脑上切到此会话');
    focus.onclick = () => submitAction(focus, '/api/session/select', target);
    box.append(node('p',pending.background ? '当前同步已保存的消息。切到电脑前台可查看实时输出。' :
      '此会话有待处理的请求。切换后可查看桌面请求卡。'), focus);
  } else if (pending.unavailable) {
    box.append(node('p','电脑正在处理请求，人工确认卡就绪后会自动显示。'));
    const retry = node('button','重新检查');
    retry.onclick = () => refresh();
    box.append(retry);
  }
  box.hidden = !box.childElementCount;
}

function refresh() {
  if (!token || document.hidden) return;
  if (reading && reading.target === chosen) { queued = true; return reading.promise; }
  reading?.controller.abort();
  const job = reading = {target:chosen, controller:new AbortController()};
  queued = false;
  job.promise = readState(job.controller).finally(() => {
    if (reading !== job) return;
    reading = null;
    if (queued) { queued = false; refresh(); }
  });
  return job.promise;
}

async function readState(controller) {
  if (!token) return;
  const request = ++revision;
  let received = false;
  try {
    const path = '/api/state' + (chosen ? '?session_id=' + encodeURIComponent(chosen) : '');
    const data = await api(path, undefined, online && !switching && path === statePath ? stateTag : '', controller);
    if (request !== revision || !token) return;
    failures = 0;
    pairing.forgetInvitation();
    if (!data) { if (busy && !output) stateTag = ''; return; }
    received = true;
    stateTag = data.stamp;
    statePath = path;
    const snap = data.snapshot || {};
    const changed = windowId !== data.window_id || sessionId !== (snap.session_id || data.session_id || '');
    const nextWindows = data.windows || [];
    const previousOptions = windows.map(w => [w.session_id,w.title]);
    windows = nextWindows;
    windowId = data.window_id || '';
    sessionId = snap.session_id || data.session_id || '';
    online = true;
    $('offline').hidden = true;
    displayFailed = false;
    $('retryBtn').textContent = '立即重试';
    switching = false;
    if (changed && $('modelSheet').open) $('modelSheet').close();
    if (changed && $('workSheet').open) $('workSheet').close();
    if (changed || !data.live) clearOutput();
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
    runId = win?.request_id || '';
    busy = ['thinking','streaming','tool_running'].includes(win?.state) && !win?.permission_id && !win?.question_id;
    $('runText').textContent = win?.state === 'tool_running' ? '执行工具中' : win?.state === 'thinking' ? '思考中' : '生成中';
    if (win?.queued) $('runText').textContent += ' · 排队 ' + win.queued;
    renderOpened();
    if (changed) leftEdge = null;
    const older = leftEdge === null ? [] : messages.filter(m => m.index >= leftEdge && m.index < snap.offset);
    const tail = snap.messages || [];
    if (older.length && tail.length && older.at(-1).index + 1 !== tail[0].index) {
      leftEdge = null;
      renderMessages(tail, true);
    } else renderMessages([...older,...tail], changed);
    const empty = $('messageRows').querySelector('.empty');
    if (empty && win && !tail.length) {
      empty.textContent = win.permission_id || win.question_id || win.state === 'question' ?
        '请处理下方请求，对话将继续。' : busy ? '' : '发一条消息，开始这段对话。';
    }
    renderPending(data.pending || {}, win);
    if (data.live) followOutput();
    controls();
    status(!win ? '等待电脑窗口' : win.permission_id ? '等待授权' : win.question_id ? '等待回答' :
      win.state === 'question' ? '等待处理' : win.state === 'error' ? '出错' : busy ? '正在生成' : '已连接', busy ? 'busy' : 'on');
  } catch (err) {
    if (request === revision && token && !document.hidden) {
      stateTag = '';
      displayFailed = received;
      if (displayFailed) {
        // 渲染失败不会靠断开并重连修复。允许手动刷新页面，保留会话草稿。
        $('offlineText').textContent = '已连接电脑，页面显示异常。请刷新页面。';
        $('retryBtn').textContent = '刷新页面';
        online = false;
        controls();
        status('显示异常', '');
        return;
      }
      failures++;
      // 已连接时给一次短暂抖动留出恢复机会。真实断网和首次加载失败即时提示。
      if (online && !switching && navigator.onLine !== false && failures === 1) return;
      online = false;
      clearOutput();
      $('retryBtn').textContent = '立即重试';
      $('offlineText').textContent = err.message + '。自动重连中，草稿已保留。';
      $('offline').hidden = false;
      status('离线', '');
      $('activity').title = err.message;
      controls();
    }
  }
}

async function submitAction(button, path, body) {
  const fromSheet = $('sheet').contains(button);
  const action = fromSheet ? 'session' : $('pending').contains(button) ? 'pending' : path;
  if (!online || switching || actionsPending.has(action)) return;
  actionsPending.add(action);
  controls();
  const revision = sheetRevision;
  const oldLabel = button.textContent;
  if (action === 'pending') button.textContent = '正在提交…';
  button.disabled = true;
  try {
    const data = await api(path, body);
    if (path === '/api/session/select') chosen = data.session_id || '';
    if (path.startsWith('/api/session/')) {
      if (path === '/api/session/new') chosen = '';
      if (revision === sheetRevision && $('sheet').open) $('sheet').close();
    }
    if (path === '/api/question') {
      answerDrafts.delete(JSON.stringify([body.session_id,body.request_id,body.call_id]));
      notify('回答已提交到电脑');
    }
    if (path === '/api/permission') notify(body.decision === 'allow' ? '已允许本次调用' : '已拒绝本次调用');
    if (path === '/api/interrupt') notify('已提交停止请求');
    stateTag = '';
    await refresh();
    return true;
  } catch (err) {
    if (fromSheet) {
      if (revision === sheetRevision && $('sheet').open) sheetStatus(err.message);
    } else notify(err.message);
    await refresh();
    return false;
  } finally {
    if (action === 'pending') button.textContent = oldLabel;
    actionsPending.delete(action);
    button.disabled = false;
    controls();
  }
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
  } else if (event.type === 'windows' || (event.type === 'activity' &&
             (event.event?.session_id === sessionId || ['permission','question','question_closed','permission_closed'].includes(event.event?.event_type)))) {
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
    stateTag = '';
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
    if (epoch === generation && stream === controller) { connected = false; stream = null; stateTag = ''; }
  }
}

function logout(message = '') {
  clearOutput();
  document.onvisibilitychange = null;
  generation++;
  revision++;
  clearTimeout(timer);
  stream?.abort();
  stream = null;
  reading?.controller.abort();
  reading = null;
  stateTag = statePath = '';
  failures = 0;
  displayFailed = false;
  busy = switching = queued = false;
  connected = false;
  try { localStorage.removeItem(TOKEN_KEY); } catch { /* 存储受限，仍清理内存。 */ }
  online = false;
  $('offline').hidden = true;
  token = chosen = windowId = sessionId = pendingKey = '';
  drafts.clear();
  answerDrafts.clear();
  fileDrafts.clear();
  pickerSession = '';
  $('files').value = '';
  renderFiles();
  try { sessionStorage.removeItem(DRAFTS_KEY); } catch { /* 草稿已从内存清除。 */ }
  $('input').value = '';
  $('sheet').close();
  $('modelSheet').close();
  $('workSheet').close();
  $('openedList').replaceChildren();
  $('openedList').signature = '';
  windows = [];
  messages = [];
  $('winSel').replaceChildren();
  $('attentionBtn').hidden = true;
  document.title = 'DriFox · 手机对话';
  $('historyList').replaceChildren();
  $('historySearch').value = '';
  $('projectSel').replaceChildren(new Option('全部项目', ''));
  $('pending').replaceChildren();
  $('messageRows').replaceChildren();
  leftEdge = null;
  $('app').hidden = true;
  $('pair').hidden = false;
  pairing.show(message);
}
function enter() {
  $('pair').hidden = true;
  $('app').hidden = false;
  const epoch = ++generation;
  let retryAt = 0, cycle = 0;
  async function tick() {
    if (epoch !== generation) return;
    if (document.hidden) return;
    const turn = ++cycle;
    if (!stream && Date.now() >= retryAt) {
      retryAt = Date.now() + 15000;
      listen(epoch);
    }
    await refresh();
    const retry = failures === 1 && online ? 600 : Math.min(1500 * 2 ** (failures - 1), 15000);
    const delay = failures ? retry : connected && !busy ? 6000 : 1500;
    if (turn === cycle && epoch === generation && !document.hidden) timer = setTimeout(tick, delay);
  }
  document.onvisibilitychange = () => {
    clearTimeout(timer);
    if (document.hidden) {
      revision++;
      reading?.controller.abort();
      reading = null;
      queued = false;
      clearOutput();
      stream?.abort();
      stream = null;
      connected = false;
      stateTag = '';
    } else { retryAt = 0; tick(); }
  };
  tick();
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

$('winSel').onchange = e => { clearOutput(); chosen = e.target.value; switching = true; controls(); refresh(); };
function windowLabel(row) {
  if (row.permission_id) return '待授权';
  if (row.question_id) return '待回答';
  if (row.state === 'question') return '待处理';
  if (row.state === 'error') return '出错';
  if (['streaming','thinking','tool_running'].includes(row.state)) return '进行中';
  return '空闲';
}

function renderOpened() {
  const rows = windows.map(w => ({...w, label:windowLabel(w)}));
  const order = ['待授权','待回答','待处理','进行中','出错','空闲'];
  const count = rows.filter(w => order.indexOf(w.label) < 3).length;
  const others = rows.filter(w => w.session_id !== sessionId && order.indexOf(w.label) < 3);
  const reminder = $('attentionBtn');
  reminder.hidden = !others.length;
  reminder.textContent = others.length > 1 ? others.length + ' 个其他会话待处理，点此查看 ›' :
    others.length ? others[0].label + ' · ' + (others[0].title || '其他会话') + '  ›' : '';
  reminder.onclick = () => {
    if (others.length !== 1) { $('menuBtn').click(); return; }
    $('winSel').value = others[0].session_id;
    $('winSel').dispatchEvent(new Event('change'));
  };
  document.title = (count ? '(' + count + ' 个待处理) ' : '') + 'DriFox · 手机对话';
  $('attention').hidden = !count;
  $('attention').textContent = count || '';
  $('openTab').textContent = count ? '待处理 ' + count + ' · 已打开 ' + rows.length : '已打开 · ' + rows.length;
  if (!$('sheet').open || $('openedList').hidden) return;
  const list = $('openedList');
  const signature = JSON.stringify([rows,chosen,sessionId]);
  if (signature === list.signature) return;
  list.signature = signature;
  list.replaceChildren();
  for (const w of rows.sort((a,b) => order.indexOf(a.label) - order.indexOf(b.label))) {
    const item = node('button',null,'item');
    const badge = node('small',w.label);
    if (order.indexOf(w.label) < 3) badge.className = 'attention';
    item.append(node('span', w.title || '未命名会话'), badge);
    if (w.session_id === sessionId) item.setAttribute('aria-current','page');
    item.onclick = () => {
      $('sheet').close();
      $('winSel').value = w.session_id;
      $('winSel').dispatchEvent(new Event('change'));
    };
    list.append(item);
  }
  if (!rows.length) list.append(node('p','请先在电脑打开一个会话。','empty'));
}

function showTab(opened) {
  $('openTab').setAttribute('aria-pressed',String(opened));
  $('historyTab').setAttribute('aria-pressed',String(!opened));
  $('openedList').hidden = !opened;
  for (const name of ['projectSel','historySearch','historyList']) $(name).hidden = opened;
  sheetStatus();
  if (opened) {
    clearTimeout(searchTimer);
    libraryRequest++;
    projectRequest++;
    $('moreBtn').hidden = true;
    $('newSessionBtn').textContent = '在当前窗口新建';
    renderOpened();
  } else { updateNewLabel(); loadProjects(); historyList(); }
}
$('menuBtn').onclick = () => { sheetRevision++; $('sheet').showModal(); showTab(true); };
$('openTab').onclick = () => showTab(true);
$('historyTab').onclick = () => showTab(false);
$('workBtn').onclick = () => {
  if (typeof showWork !== 'function') { notify('工作记录未能加载，请刷新页面后重试'); return; }
  $('workSheet').showModal();
  showWork(false);
};
$('allWork').onclick = () => showWork(false);
$('diffWork').onclick = () => showWork(true);
$('workClose').onclick = () => $('workSheet').close();
$('workSheet').onclose = () => $('workList').replaceChildren();
$('closeBtn').onclick = () => $('sheet').close();
$('refreshBtn').onclick = () => { refresh(); if ($('openedList').hidden) { loadProjects(); historyList(); } };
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
  if (displayFailed) { location.reload(); return; }
  $('retryBtn').disabled = true;
  try { await refresh(); } finally { $('retryBtn').disabled = false; }
};
window.addEventListener('online', refresh);
$('newSessionBtn').onclick = () => submitAction($('newSessionBtn'), '/api/session/new', {window_id:windowId, session_id:sessionId, project:$('projectSel').hidden ? '' : $('projectSel').value});
$('logoutBtn').onclick = async () => {
  if (!confirm('断开此设备并清空本页草稿？下次需要重新配对。')) return;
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
async function sendMessage(steer) {
  const input = $('input');
  const draft = input.value;
  const target = sessionId;
  const body = {window_id:windowId, session_id:target, text:draft.trim()};
  if (steer) body.request_id = runId;
  const files = fileDrafts.get(target);
  const epoch = generation;
  if ($('sendBtn').disabled || !online || switching || sending || !sessionId || !(draft.trim() || files?.length) || (steer && (!busy || files?.length))) return;
  const wasBusy = busy;
  sending = true;
  renderFiles();
  controls();
  try {
    if (files?.length) body.files = await Promise.all(files.map(encodeFile));
    if (epoch !== generation) return;
    await api(steer ? '/api/steer' : body.files ? '/api/send-files' : '/api/send', body);
    if (epoch !== generation) return;
    fileDrafts.delete(target);
    $('toast').hidden = true;
    if (steer) notify('补充已送达，模型将在下一次读取上下文时看到。');
    else if (wasBusy) notify('已提交到该会话的发送队列');
    if (drafts.get(target) === draft) saveDraft(target, '');
    if (target === sessionId && input.value === draft) { input.value = ''; fitInput(); }
    await refresh();
  } catch (err) { notify(err.message); await refresh(); }
  finally { sending = false; renderFiles(); controls(); }
}
$('sendBtn').onclick = () => sendMessage(false);
$('steerBtn').onclick = () => sendMessage(true);
$('input').oninput = e => {
  saveDraft(sessionId, e.target.value);
  fitInput();
  controls();
};
$('input').onkeydown = e => {
  if (!e.isComposing && e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); $('sendBtn').click(); }
};

// 手机软键盘升起时，将输入区留在可见视口内。
function fitScreen() {
  const view = window.visualViewport;
  if (!view || view.scale !== 1) return;
  const box = $('messages');
  const stick = box.scrollHeight - box.scrollTop - box.clientHeight < 90;
  $('app').style.height = view.height + 'px';
  if (stick) box.scrollTop = box.scrollHeight;
  syncJump();
}
window.visualViewport?.addEventListener('resize', fitScreen);
window.addEventListener('pageshow', fitScreen);

const pairing = setupPairing(api, value => {
  token = value;
  try { localStorage.setItem(TOKEN_KEY, token); }
  catch { notify('浏览器限制了存储，刷新后需重新配对'); }
  enter();
});
if (token) enter();
else pairing.show();
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
