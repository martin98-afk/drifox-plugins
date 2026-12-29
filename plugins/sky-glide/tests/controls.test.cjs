// 使用原始脚本验证失焦、重复按键和暂停时的重绘。只记录绘制文字和调度次数。
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function controls() {
  const handlers = {};
  const frames = new Map();
  const labels = [];
  let nextId = 0;
  const paint = new Proxy({
    fillText(text) { labels.push(text); },
    createLinearGradient() { return { addColorStop() {} }; },
    createRadialGradient() { return { addColorStop() {} }; },
  }, { get(target, key) { return target[key] || (() => {}); } });
  function addEventListener(type, cb) { handlers[type] = cb; }
  const canvas = { style: {}, getContext: () => paint, addEventListener };
  const ctx = vm.createContext({
    document: { getElementById: () => canvas, body: { style: {} }, addEventListener },
    window: { addEventListener, innerWidth: 480, innerHeight: 270, focus() {} },
    requestAnimationFrame(fn) { frames.set(++nextId, fn); return nextId; },
    cancelAnimationFrame(id) { frames.delete(id); },
  });
  const doc = fs.readFileSync(path.join(__dirname, '../ui/game_html.py'), 'utf8');
  const source = doc.split('<script>\n').pop().split('</script>')[0];
  vm.runInContext(source.replace('__DARK__', 'false'), ctx);
  return { handlers, frames, labels };
}

test('暂停彻底停止帧调度，调整窗口不会抹掉暂停提示', () => {
  const { handlers, frames, labels } = controls();
  const key = (keyCode, opts = {}) => handlers.keydown({ keyCode, preventDefault() {}, ...opts });
  key(32);
  key(80, { repeat: true });
  assert.equal(frames.size, 1);
  key(80);
  assert.equal(frames.size, 0);
  labels.length = 0;
  handlers.resize();
  assert.ok(labels.some(label => label.includes('已暂停')));
  key(80);
  assert.equal(frames.size, 1);
  handlers.blur();
  handlers.mousedown({ button: 2 });
  key(32, { ctrlKey: true });
  assert.equal(frames.size, 0);
  handlers.mousedown({ button: 0, preventDefault() {} });
  assert.equal(frames.size, 1);
});
