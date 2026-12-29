// 本地队列试用，桥只接受保存状态和停止通知，不接入音频。
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function fixture(n, index) {
  const saved = [];
  const ctx = vm.createContext({
    window: {},
    Bridge: {
      callSync(name, payload) {
        if (name === 'save_state') saved.push(JSON.parse(payload));
        else assert.equal(name, 'audio_stop');
        return Promise.resolve();
      },
    },
    UI: {
      renderQueue() {}, toast() {}, renderNowPlaying() {}, updateProgress() {}, renderLyrics() {},
    },
  });
  const source = ['store', 'player'].map(name =>
    fs.readFileSync(path.join(__dirname, '../web', name + '.js'), 'utf8')
  ).join('\n');
  const { Store, Player } = vm.runInContext(source + '\n({Store, Player})', ctx);
  const items = Array.from({ length: n }, (_, i) => ({ id: String(i + 1), provider: 'local' }));
  Store.set({ queue: items, queueIndex: index, currentTrack: items[index] || null });
  return { Store, Player, items, saved };
}

test('排到下一首可移动既有条目，保留当前曲目并自动保存', () => {
  const { Player, Store, items, saved } = fixture(4, 2);
  Player.queueNext(items[0]);
  assert.equal(Store.get().queueIndex, 1);
  assert.equal(Store.get().currentTrack, items[2]);
  assert.deepEqual(saved[0].queue.map(t => t.id), ['2', '3', '1', '4']);
  Player.queueNext(items[2]);
  assert.equal(saved.length, 1);
  Player.queueNext({ provider: 'other', id: '1' });
  assert.equal(Store.get().queue[2].provider, 'other');
  Player.enqueue([{ provider: 'local', id: '9' }]);
  assert.equal(saved.at(-1).queue.at(-1).id, '9');
});

test('空队列插入、移除当前项和清空不残留播放状态', () => {
  const { Store, Player, saved } = fixture(0, -1);
  Player.queueNext({ provider: 'local', id: '1' });
  assert.equal(Store.get().queue.length, 1);
  assert.equal(Store.get().currentTrack, null);
  Store.set({ currentTrack: Store.get().queue[0], queueIndex: 0, position: 13, lyrics: ['测试'] });
  Player.removeFromQueue(0);
  assert.equal(Store.get().queueIndex, -1);
  assert.equal(Store.get().lyrics.length, 0);
  assert.equal(Store.get().position, 0);
  assert.equal(saved.at(-1).current_track, null);
  Player.clearQueue();
  assert.equal(saved.at(-1).queue.length, 0);
});

test('超长队列保存的索引仍然对应当前条目', () => {
  const { Player, saved } = fixture(310, 307);
  Player.queueNext({ provider: 'local', id: '320' });
  const state = saved[0];
  assert.equal(state.queue.length, 200);
  assert.equal(state.queue[state.queue_index].id, '308');
  assert.equal(state.queue[state.queue_index + 1].id, '320');
});

test('队列反馈独占一行，切换视图后丢弃迟到的结果', () => {
  const host = () => ({
    nodes: [],
    set textContent(value) { this.nodes.length = 0; },
    appendChild(node) { this.nodes.push(node); },
  });
  const button = { classList: { toggle() {} } };
  const ctx = vm.createContext({
    setTimeout() {}, clearTimeout() {}, coverUrl() {},
    document: { hidden: false, body: button, createElement: () => ({}) },
    Store: { get: () => ({}), set() {} },
  });
  const source = fs.readFileSync(path.join(__dirname, '../web/ui.js'), 'utf8');
  const UI = vm.runInContext(source + '\nUI', ctx);
  const main = host();
  const queue = host();
  Object.assign(UI.els, {
    btnLyrics: button, toastHost: main, queueFeedback: queue,
    queuePanel: { classList: { contains: () => true } },
  });
  const feedback = UI.feedbackScope();
  feedback('第一次');
  feedback('第二次');
  assert.equal(queue.nodes.length, 1);
  assert.equal(queue.nodes[0].textContent, '第二次');
  assert.equal(main.nodes.length, 0);
  UI.switchView('market');
  feedback('之前的操作');
  assert.equal(queue.nodes.length + main.nodes.length, 0);
});
