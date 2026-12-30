'use strict';
// 只展示当前会话已收到的工具记录与差异片段，不主动读取电脑上的文件。
function parseArguments(call) {
  try {
    const data = JSON.parse(call.arguments);
    return data && typeof data === 'object' ? data : {};
  } catch { return {}; }
}

function collectWork(rows) {
  const calls = new Map(), tools = [], diffs = [];
  for (const row of rows) {
    for (const call of row.tool_calls || []) {
      const args = parseArguments(call);
      const file = String(args.file_path || args.filePath || args.path || '');
      const title = [call.name || '工具', file].filter(Boolean).join(' · ');
      const item = {title, input:call.arguments + (call.truncated ? '\n…参数已截断' : ''), output:null};
      tools.push(item);
      if (call.id) calls.set(call.id, item);
      const old = args.old_string ?? args.oldString, next = args.new_string ?? args.newString;
      if (typeof old === 'string' && typeof next === 'string') {
        const lines = (text, prefix) => text ? text.split('\n').map(line => prefix + line) : [];
        diffs.push({title:'编辑请求 · ' + title, lines:[...lines(old,'-'), ...lines(next,'+')]});
      } else if (typeof args.patch === 'string') {
        diffs.push({title:'补丁请求 · ' + title, lines:args.patch.split('\n')});
      }
    }
    const content = row.content || '';
    if (row.role === 'tool') {
      const call = calls.get(row.tool_call_id);
      if (call) call.output = content;
      else tools.push({title:row.name || '工具输出', input:'', output:content});
      if (/^(diff --git |@@ -\d|--- [^\n]+\n\+\+\+ )/m.test(content)) {
        diffs.push({title:'工具输出 · ' + (call?.title || row.name || '差异'), lines:content.split('\n')});
      }
    }
    if (row.role === 'assistant') {
      for (const match of content.matchAll(/^\x60{3}(?:diff|patch)\s*\n([\s\S]*?)^\x60{3}/gm)) {
        diffs.push({title:'回复中的差异', lines:match[1].trimEnd().split('\n')});
      }
    }
  }
  return {tools:tools.reverse(), diffs:diffs.reverse()};
}

function showWork(changes) {
  const list = $('workList');
  const items = collectWork(messages);
  const target = sessionId;
  $('allWork').textContent = '工具输出 · ' + items.tools.length;
  $('diffWork').textContent = '差异片段 · ' + items.diffs.length;
  $('allWork').setAttribute('aria-pressed',String(!changes));
  $('diffWork').setAttribute('aria-pressed',String(changes));
  $('workHint').textContent = changes ? '仅含已加载消息中的片段。点选一行，将反馈加入草稿。' : '按最新调用排序。回到对话加载更早的消息后可查看更多。';
  list.replaceChildren();
  const records = changes ? items.diffs : items.tools;
  for (const [index, item] of records.entries()) {
    const detail = node('details');
    detail.append(node('summary',item.title));
    detail.addEventListener('toggle', () => {
      if (!detail.open || detail.childElementCount > 1) return;
      if (!changes) {
        if (item.input) detail.append(node('small','参数'), node('pre',item.input));
        detail.append(node('small','输出'), node('pre',item.output === null ? '当前记录中还没有输出' : item.output || '无文本输出'));
        return;
      }
      const code = node('div',null,'diff-lines');
      let offset = 0;
      const more = node('button','显示更多行');
      function extend() {
        for (const line of item.lines.slice(offset,offset+160)) {
          const number = ++offset;
          const style = line.startsWith('+') && !line.startsWith('+++') ? 'plus' :
            line.startsWith('-') && !line.startsWith('---') ? 'minus' : '';
          const button = node('button', null, style);
          button.append(node('span', String(number)), document.createTextNode(line || ' '));
          button.onclick = () => {
            if (target !== sessionId || !target || switching) return;
            const input = $('input');
            const quote = line.length > 360 ? line.slice(0,360) + '…' : line;
            input.value += (input.value ? '\n' : '') + '关于「' + item.title + '」片段第 ' + number + ' 行\n> ' + quote + '\n';
            input.dispatchEvent(new Event('input'));
            $('workSheet').close();
            input.focus();
          };
          code.append(button);
        }
        more.hidden = offset >= item.lines.length;
      }
      more.onclick = extend;
      detail.append(code, more);
      extend();
    });
    if (index === 0) detail.open = true;
    list.append(detail);
  }
  if (!records.length) list.append(node('p',changes ? '还没有可查看的差异片段' : '这段对话暂时没有工具记录','empty'));
  list.scrollTop = 0;
}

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
