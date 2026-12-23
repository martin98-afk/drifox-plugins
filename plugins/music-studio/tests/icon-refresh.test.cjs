// Servo 不因 CSS color 变化重绘已渲染 SVG：主题切换后必须把 currentColor
// 烤成具体色值并替换节点，且状态色（active/liked）变化后要能重烤。
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../web/theme.js'), 'utf8');

function loadTheme(overrides) {
  const timers = [];
  const context = vm.createContext({
    document: {
      documentElement: { style: { setProperty() {} } },
      body: { classList: { add() {}, remove() {} } },
    },
    getComputedStyle: () => ({ color: 'rgba(15, 23, 42, 0.6)' }),
    setTimeout(fn) { timers.push(fn); return timers.length; },
    clearTimeout() {},
    URL,
    Image: function () {},
    ...overrides,
  });
  return { Theme: vm.runInContext(source + '\nTheme;', context), timers };
}

test('bakeTemplate 把 currentColor 换成具体色值', () => {
  const { Theme } = loadTheme();
  const tpl = '<svg fill="none" stroke="currentColor"><path d="M1 1" fill="currentColor"/></svg>';
  const out = Theme.bakeTemplate(tpl, 'rgba(15, 23, 42, 0.6)');
  assert.equal(out.includes('currentColor'), false);
  assert.equal(out.includes('stroke="rgba(15, 23, 42, 0.6)"'), true);
  assert.equal(out.includes('fill="rgba(15, 23, 42, 0.6)"'), true);
});

test('refreshIcons 合并多次触发，延迟到 color 过渡结束后执行', () => {
  const { Theme, timers } = loadTheme();
  const root = { querySelectorAll: () => [] };
  Theme.refreshIcons(root);
  Theme.refreshIcons(root);
  assert.equal(timers.length, 1, '连续调用只排一个定时器');
  timers[0]();
  // 定时器跑完后再次调用可以重新排
  Theme.refreshIcons(root);
  assert.equal(timers.length, 2);
});

test('模板不写进 DOM 属性：Servo 下属性值含 < > \" 会让整个 SVG 不绘制', () => {
  assert.equal(source.includes('data-icon-tpl'), false);
  assert.equal(source.includes('new WeakMap'), true);
});

test('无 currentColor 的 SVG 与空 root 不报错', () => {
  const { Theme, timers } = loadTheme();
  Theme.refreshIcons(null);
  Theme.refreshIcons(undefined);
  Theme.refreshIcons({ querySelectorAll: () => [] });
  timers.forEach((fn) => fn());
});
