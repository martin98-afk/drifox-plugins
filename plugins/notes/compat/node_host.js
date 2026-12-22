'use strict';
/**
 * DriFox 兼容宿主：原样加载 CodeFox 原版 sidebar-note 的 main.js。
 *
 * 通信（stdin/stdout 行协议）：
 *   stdin  → {"id", "channel", "payload", "workspace"}  /  {"type":"shutdown"}
 *   stdout → {"id", "ok", "result"} / {"id", "ok": false, "error", "code"}
 *          / {"event": "clipboard"|"toast"|"ui.revealView", ...} / {"type":"ready"}
 * stdout 的协议行带前缀 @@DNFX@@，main.js 自己的 console.log 改道到 stderr。
 *
 * 提供原 main.js 依赖的 CodeFox 全局 `pi`：
 *   pi.plugin.getDataPath / pi.workspace.get / pi.ui.revealView / pi.ui.showToast
 *   pi.commands.register / unregister / pi.clipboard.writeText / pi.app.getLocale
 */
const readline = require('node:readline');
const os = require('node:os');
const path = require('node:path');

const PREFIX = '@@DNFX@@';
const realStdoutWrite = process.stdout.write.bind(process.stdout);
function send(obj) {
  realStdoutWrite(PREFIX + JSON.stringify(obj) + '\n');
}
// 原 main.js 的 log() 用 console.log；改道 stderr，避免污染行协议
console.log = (...args) => { process.stderr.write(args.map((x) => String(x)).join(' ') + '\n'); };
console.info = console.log;
console.warn = console.log;

const dataDir = process.env.DRIFOX_NOTE_DATA_DIR
  || path.join(os.homedir(), '.drifox', 'plugin_data', 'notes');
const locale = process.env.DRIFOX_LOCALE || 'zh-CN';

// pi.workspace.get() 的返回形态按原 main.js 的 currentProject() 需要：
// roots: [{path, primary: true}], path, name
let workspace = { roots: [], path: '', name: '' };
function normalizeWorkspace(raw) {
  if (!raw || typeof raw !== 'object') return { roots: [], path: '', name: '' };
  const root = String(raw.project_root || raw.root || raw.path || '');
  const name = String(raw.project_name || raw.name || '');
  if (!root) return { roots: [], path: '', name };
  return {
    roots: [{ path: root, primary: true, name }],
    path: root,
    name: name || path.basename(root.replace(/[\\/]+$/, '')) || '',
  };
}

global.pi = {
  plugin: {
    getDataPath: async () => dataDir,
  },
  workspace: {
    get: async () => workspace,
  },
  ui: {
    revealView: async () => { send({ event: 'ui.revealView' }); },
    showToast: async (message, kind) => {
      send({ event: 'toast', message: String(message || ''), kind: String(kind || 'info') });
    },
  },
  commands: {
    register: async () => {},
    unregister: async () => {},
  },
  clipboard: {
    writeText: async (text) => { send({ event: 'clipboard', text: String(text || '') }); },
  },
  app: {
    getLocale: async () => locale,
  },
};

let mod = null;
try {
  mod = require(path.join(__dirname, '..', 'main.js'));
} catch (error) {
  process.stderr.write('node_host: load main.js failed: ' + ((error && error.stack) || error) + '\n');
  process.exit(1);
}

const ready = (async () => {
  try {
    if (typeof mod.onLoad === 'function') await mod.onLoad();
    send({ type: 'ready', dataDir });
  } catch (error) {
    send({ type: 'fatal', error: String((error && error.message) || error) });
    process.stderr.write('node_host: onLoad failed: ' + ((error && error.stack) || error) + '\n');
  }
})();

let chain = Promise.resolve();

async function handleRequest(msg) {
  const id = msg.id;
  try {
    await ready;
    if (msg.workspace !== undefined) workspace = normalizeWorkspace(msg.workspace);
    if (typeof mod.onPanelInvoke !== 'function') throw new Error('main.js 缺少 onPanelInvoke');
    const payload = msg.payload && typeof msg.payload === 'object' ? msg.payload : {};
    const result = await mod.onPanelInvoke(String(msg.channel || ''), payload);
    send({ id, ok: true, result: result === undefined ? null : result });
  } catch (error) {
    send({
      id,
      ok: false,
      error: String((error && error.message) || error),
      code: String((error && error.code) || ''),
    });
  }
}

function shutdown() {
  if (shutdown.done) return;
  shutdown.done = true;
  Promise.resolve()
    .then(() => (typeof mod.onUnload === 'function' ? mod.onUnload() : null))
    .catch((error) => process.stderr.write('node_host onUnload failed: ' + ((error && error.stack) || error) + '\n'))
    .finally(() => process.exit(0));
}

const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
rl.on('line', (line) => {
  if (!line) return;
  let msg;
  try { msg = JSON.parse(line); } catch (_) { return; }
  if (!msg || typeof msg !== 'object') return;
  if (msg.type === 'shutdown') { shutdown(); return; }
  if (msg.id === undefined) return;
  // 串行处理请求，和原主进程一样按顺序落盘
  chain = chain
    .then(() => handleRequest(msg))
    .catch((error) => process.stderr.write('node_host request failed: ' + ((error && error.stack) || error) + '\n'));
});
rl.on('close', shutdown);
process.on('SIGTERM', shutdown);
process.on('SIGINT', shutdown);
process.on('uncaughtException', (error) => {
  process.stderr.write('node_host uncaught: ' + ((error && error.stack) || error) + '\n');
});
