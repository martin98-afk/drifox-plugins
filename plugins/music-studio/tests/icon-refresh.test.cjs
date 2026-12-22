// Servo 不因 CSS color 变化重绘已渲染 SVG：主题切换后必须把 currentColor
// 烤成具体色值并替换节点，且状态色（active/liked）变化后要能重烤。
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../web/theme.js'), 'utf8');

function makeSvg(html, color) {
  const svg = {
    _html: html,
    getAttribute(name) {
      const m = new RegExp(name + '="([^"]*)"').exec(this._html);
      return m ? m[1] : null;
    },
    setAttribute(name, value) {
      this._html = this._html.replace(new RegExp(name + '="[^"]*"'), `${name}="${value}"`);
    },
    get outerHTML() { return this._html; },
    get parentNode() { return this._parent; },
  };
  svg._parent = {
    replaceChild(fresh, old) {
      const i = this.children.indexOf(old);
      if (i >= 0) this.children[i] = fresh;
      fresh._parent = this;
    },
  };
  svg._color = color || 'rgba(15, 23, 42, 0.6)';
  return svg;
}

function makeRoot(svgList) {
  const parent = svgList[0] && svgList[0]._parent;
  return {
    querySelectorAll() { return svgList; },
  };
}

test('currentColor 的 SVG 在主题切换后烤成实际色值', () => {
  const svg = makeSvg('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M1 1"/></svg>');
  const root = { querySelectorAll: () => [svg] };
  const timers = [];
  const context = vm.createContext({
    document: {
      documentElement: { style: { setProperty() {} } },
      body: { classList: { add() {}, remove() {} } },
      querySelectorAll: () => [svg],
    },
    getComputedStyle: () => ({ color: 'rgba(15, 23, 42, 0.6)' }),
    setTimeout(fn) { timers.push(fn); return 1; },
    clearTimeout() {},
    URL,
    Image: function () {},
  });
  const Theme = vm.runInContext(source + '\nTheme;', context);
  Theme.refreshIcons(root);
  assert.equal(timers.length, 1);
  timers.shift()();
  // 原 svg 被替换成 fresh 节点，currentColor 烤成 rgba(15, 23, 42, 0.6)
  const fresh = svg._parent.children[0];
  assert.notEqual(fresh, svg);
  assert.match(fresh.outerHTML, /stroke="rgba\(15, 23, 42, 0\.6\)"/);
  assert.doesNotMatch(fresh.outerHTML, /currentColor/);
  assert.ok(fresh.getAttribute('data-icon-tpl'), '保留原始模板供状态色重烤');
});

test('已烤过的图标在状态色变化后按模板重烤，不被旧色钉住', () => {
  let color = 'rgba(15, 23, 42, 0.6)';
  const svg = makeSvg('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M1 1"/></svg>');
  const root = { querySelectorAll: () => [svg] };
  const timers = [];
  const context = vm.createContext({
    document: { documentElement: { style: { setProperty() {} } }, body: { classList: { add() {}, remove() {} } } },
    getComputedStyle: () => ({ color }),
    setTimeout(fn) { timers.push(fn); return 1; },
    clearTimeout() {},
    URL,
    Image: function () {},
  });
  const Theme = vm.runInContext(source + '\nTheme;', context);
  Theme.refreshIcons(root);
  timers.shift()();
  color = 'rgb(37, 99, 235)';  // active 态
  Theme.refreshIcons(root);
  timers.shift()();
  const fresh = svg._parent.children[0];
  assert.match(fresh.outerHTML, /stroke="rgb\(37, 99, 235\)"/);
});
