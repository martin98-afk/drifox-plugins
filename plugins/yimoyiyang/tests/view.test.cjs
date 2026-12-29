// 复用面板原脚本，仅隔离宿主通道和渲染。
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function fixture() {
  const requests = [];
  const errors = [];
  const dom = { query: '' };
  const ctx = vm.createContext({
    dom, setTimeout, clearTimeout, openDrawer: null, document: { hidden: false },
    kit: { toast: message => errors.push(message) },
    drifox: {
      rpc(name) {
        if (['question', 'work', 'copy_prompt'].includes(name)) return new Promise((resolve, reject) => requests.push({ resolve, reject }));
        return Promise.resolve({});
      },
    },
  });
  const source = fs.readFileSync(path.join(__dirname, '../ui/view.js'), 'utf8');
  const panel = vm.runInContext(source.replace(/boot\(\);\s*$/, '') + `
    app = { search: { set(q) { dom.query = q; } } };
    renderCurrentTab = renderQuestions = renderDetailLoading = loadTaskBoard = renderDetail = () => {};
    state.ready = true;
    ({state, onSearchInput, openQuestion, openWork, copyPrompt, switchTab, backToQuestions, clearQuestionFilters})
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
