// 复用面板原脚本，仅隔离宿主通道和渲染。
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function fixture() {
  const requests = [];
  const errors = [];
  const dom = { query: '', saves: 0 };
  const frames = new Map();
  let frameId = 0;
  dom.paint = () => { for (const fn of frames.values()) fn(); frames.clear(); };
  const ctx = vm.createContext({
    dom, setTimeout, clearTimeout, openDrawer: null, openMenu: null, document: { hidden: false },
    requestAnimationFrame(fn) { frames.set(++frameId, fn); return frameId; },
    cancelAnimationFrame(id) { frames.delete(id); },
    kit: { toast: message => errors.push(message) },
    drifox: {
      rpc(name, args) {
        if (name === 'ui_state') { dom.saves++; dom.saved = structuredClone(args.state); }
        if (['question', 'work', 'copy_prompt', 'use_prompt_with_references'].includes(name)) {
          return new Promise((resolve, reject) => requests.push({ name, args: structuredClone(args), resolve, reject }));
        }
        return Promise.resolve({});
      },
    },
  });
  const source = fs.readFileSync(path.join(__dirname, '../ui/view.js'), 'utf8');
  const panel = vm.runInContext(source.replace(/boot\(\);\s*$/, '') + `
    app = { clear() {}, search: { set(q) { dom.query = q; } } };
    renderCurrentTab = renderQuestions = renderDetailLoading = renderDetail = clearView;
    loadTaskBoard = () => {};
    state.ready = state.uiRestored = true;
    ({state, onSearchInput, openQuestion, openWork, copyPrompt, switchTab, backToQuestions,
      clearQuestionFilters, fillList, restoreUiState, jumpToWorks, onNavigateKey, setPanelVisible,
      usePromptWithReferences, finishReferenceWrite})
  `, ctx);
  return { ...panel, dom, errors, requests };
}

test('详情回退与切页分别恢复各自的搜索和页码', async () => {
  const panel = fixture();
  panel.onSearchInput('阅读');
  panel.openQuestion('first');
  assert.equal(panel.dom.query, '');
  panel.onSearchInput('作者');
  panel.backToQuestions();
  assert.equal(panel.dom.query, '阅读');
  panel.switchTab('works');
  panel.onSearchInput('工作台');
  panel.state.wPage = 3;
  panel.switchTab('questions');
  await new Promise(resolve => setTimeout(resolve, 220));
  assert.equal(panel.dom.query, '阅读');
  assert.equal(panel.state.wPage, 3);
  assert.equal(panel.state.wQuery, '工作台');
  Object.assign(panel.state, { domain: '设计', category: '网页', onlyFav: true });
  panel.clearQuestionFilters();
  assert.equal(panel.dom.query, '');
  assert.equal(panel.state.domain + panel.state.category, '');
  assert.equal(panel.state.onlyFav, false);
});

test('快速重新进入同题后，旧请求失败不会退出新详情', async () => {
  const panel = fixture();
  panel.openQuestion('a');
  panel.backToQuestions();
  panel.openQuestion('a');
  panel.requests[0].reject(new Error('旧请求失败'));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(panel.state.detailLoading, true);
  assert.deepEqual(panel.errors, []);
  panel.requests[1].resolve({ question: { id: 'a' }, works: [] });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(panel.state.question.id, 'a');
  assert.equal(panel.state.detailLoading, false);
});

test('切页后不弹旧作品抽屉或复制成功消息', async () => {
  const panel = fixture();
  panel.copyPrompt('a', '');
  panel.openWork('a', 'b');
  panel.switchTab('works');
  panel.requests[0].resolve({});
  panel.requests[1].resolve({ title: '旧作品' });
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(panel.errors, []);
});

test('参考图带上当前版本，重复点击不会发起第二个下载', async () => {
  const panel = fixture();
  const pending = panel.usePromptWithReferences('task', 'long');
  panel.usePromptWithReferences('task', 'short');
  assert.equal(panel.requests.length, 1);
  const { args, resolve } = panel.requests[0];
  assert.deepEqual(args, { task: 'task', variant: 'long', request: '1' });
  resolve({ pending: true });
  await pending;
  panel.finishReferenceWrite({ request: 'other', ok: true, references: 99 });
  panel.finishReferenceWrite({ request: args.request, ok: true, references: 2 });
  assert.equal(panel.errors.at(-1), '已写入提示词，草稿中有 2 张本题参考图');
});

// 与 kit.list 相同的固定行高契约；外层题面比作品列表多一个可变高度的头部。
function listFixture(height = 96) {
  const node = {
    isConnected: true, clientHeight: 420, clientWidth: 480, scrollTop: 0,
    addEventListener(name, callback) { this[name] = callback; },
    getBoundingClientRect() { return { top: 0 }; },
  };
  return {
    node, rowHeight: height, keyOf: row => row.id,
    update(items, top) { this.items = items; this.node.scrollTop = top || 0; },
  };
}
const rows = Array.from({ length: 330 }, (_, i) => ({ id: 'r' + i }));

test('滚动后立刻切换，按首行键和行内偏移恢复；新检索从顶部开始', () => {
  const p = fixture();
  const questions = listFixture();
  p.fillList('questions', questions, rows, ['']);
  questions.node.scrollTop = 14321;
  p.switchTab('works');
  const works = listFixture(72);
  p.fillList('works', works, rows, ['模型', 2]);
  works.node.scrollTop = 700;
  p.switchTab('questions');
  const next = listFixture();
  p.fillList('questions', next, [{ id: 'new' }, ...rows], ['']);
  assert.equal(next.node.scrollTop, 14321 + 96);
  assert.equal(p.dom.saved.scroll.works.top, 700);
  p.fillList('questions', next, rows, ['新搜索']);
  assert.equal(next.node.scrollTop, 0);
  p.fillList('works', works, rows, ['模型', 3]);
  assert.equal(works.node.scrollTop, 0);
});

test('工作台隐藏立刻存档，视图重建不依赖原 DOM；回切时再次隐藏不消费旧帧', () => {
  const p = fixture();
  const boardList = listFixture(64);
  const { node } = boardList;
  p.switchTab('board');
  p.fillList('board', boardList, rows, ['总榜']);
  node.scrollTop = 2077;
  node.scroll({ currentTarget: node });
  // 还没到 200ms，宿主先把 WebView 缩为 1×1 再通知隐藏。
  node.clientHeight = node.clientWidth = 1;
  p.setPanelVisible(false);
  node.scrollTop = 0;
  p.setPanelVisible(true);
  p.setPanelVisible(false);
  p.dom.paint();
  assert.equal(node.scrollTop, 0);
  const next = fixture();
  next.restoreUiState(p.dom.saved);
  assert.equal(next.state.tab, 'board');
  const board = listFixture(64);
  next.fillList('board', board, rows, ['总榜']);
  assert.equal(board.node.scrollTop, 2077);
});

test('列表持续滚动只落一次存档，锚点丢失时按像素回退', async () => {
  const p = fixture();
  const list = listFixture();
  p.fillList('questions', list, rows, []);
  for (const top of [104, 305, 503]) {
    list.node.scrollTop = top;
    list.node.scroll({ currentTarget: list.node });
  }
  await new Promise(resolve => setTimeout(resolve, 245));
  assert.equal(p.dom.saves, 1);
  assert.equal(p.dom.saved.scroll.questions.id, 'r5');
  const fresh = fixture();
  fresh.restoreUiState(p.dom.saved);
  const other = listFixture();
  fresh.fillList('questions', other, rows.slice(6), []);
  assert.equal(other.node.scrollTop, 503);
});

test('题面按题目隔离；重建时跟随提示词高度变化，榜单跳转可回到独立作品页', () => {
  const p = fixture();
  const show = (panel, task, head) => {
    const outer = listFixture().node;
    const list = listFixture(84);
    list.node.getBoundingClientRect = () => ({ top: head - outer.scrollTop });
    panel.fillList('detail:' + task, list, rows, [''], outer);
    return outer;
  };
  p.openQuestion('first');
  Object.assign(p.state, { worksShown: 80, variant: 'long', promptOpen: true, wQuery: '原条件', wPage: 3 });
  show(p, 'first', 180).scrollTop = 1215;
  p.switchTab('board');
  p.jumpToWorks('model');
  assert.equal(p.dom.query, 'model');
  const next = fixture();
  next.restoreUiState(p.dom.saved);
  next.onNavigateKey({ key: 'Escape', preventDefault() {} });
  assert.equal(next.state.tab, 'board');
  next.switchTab('works');
  assert.equal(next.dom.query, '原条件');
  assert.equal(next.state.wPage, 3);
  next.switchTab('questions');
  assert.equal(next.state.taskId, 'first');
  assert.equal(show(next, 'first', 210).scrollTop, 1245);
  next.backToQuestions();
  next.openQuestion('second');
  assert.equal(show(next, 'second', 220).scrollTop, 0);
  next.backToQuestions();
  next.openQuestion('first');
  assert.equal(next.state.variant, 'long');
  assert.equal(next.state.worksShown, 80);
  assert.equal(next.state.promptOpen, true);
  assert.equal(show(next, 'first', 180).scrollTop, 1215);
});
