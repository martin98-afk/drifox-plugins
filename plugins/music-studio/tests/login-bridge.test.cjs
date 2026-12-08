// 通过真实桥接代码回放手机确认、关窗取消和普通接口超时。
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function setup() {
  const timers = new Map();
  const window = { qt: { webChannelTransport: {} } };
  const music = {
    netease_login_window: () => 'login',
    get_charts: () => 'charts',
    resultReady: { connect(callback) { this.send = callback; } },
  };
  const context = vm.createContext({
    window,
    QWebChannel: function (_, ready) { ready({ objects: { music } }); },
    setTimeout(fn, ms) {
      const id = Symbol();
      timers.set(id, { fn, ms });
      return id;
    },
    clearTimeout(id) { timers.delete(id); },
  });
  const source = fs.readFileSync(path.join(__dirname, '../web/bridge.js'), 'utf8');
  const bridge = vm.runInContext(source + '\nBridge', context);
  return {
    bridge,
    async elapse(ms) {
      await new Promise(setImmediate);
      for (const timer of timers.values()) if (timer.ms <= ms) timer.fn();
    },
    reply: (id, data) => music.resultReady.send(id, JSON.stringify(data)),
  };
}

test('手机在一分钟后确认，账号结果仍能回到播放器', async () => {
  const host = setup();
  const login = host.bridge.call('netease_login_window');
  await host.elapse(60000);
  host.reply('login', { ok: true, data: { nickname: '测试账号' } });
  assert.equal((await login).nickname, '测试账号');
});

test('用户关窗后收到取消原因，普通接口仍有超时保护', async () => {
  const host = setup();
  const login = host.bridge.call('netease_login_window');
  const charts = host.bridge.call('get_charts');
  const timedOut = assert.rejects(charts, /请求超时/);
  await host.elapse(30000);
  host.reply('login', { ok: false, error: '已取消' });
  await assert.rejects(login, /已取消/);
  await timedOut;
});
