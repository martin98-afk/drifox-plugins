import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import readline from 'node:readline';
import { randomBytes } from 'node:crypto';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';

const [root, variant, appearance] = process.argv.slice(2);
if (!path.isAbsolute(root) || !['simple', 'classic'].includes(variant)) throw Error('启动参数无效');
const base = path.join(import.meta.dirname, variant);
const manifest = JSON.parse(fs.readFileSync(path.join(base, 'manifest.json')));
const id = manifest.id;
const prefix = '/api/apps/' + id;
const dataDir = path.join(root, id);
fs.mkdirSync(dataDir, { recursive: true });
const secret = randomBytes(32).toString('hex');
const toolToken = randomBytes(32).toString('hex');
const cookieName = 'player_' + secret.slice(0, 12);
const pending = new Map();
const playerVolume = Number(process.argv[5] ?? 70);
const playerSource = ['bilibili','netease','tencent','kugou'].includes(process.argv[6]) ? process.argv[6] : 'netease';
const subscribers = new Set();
let cooldown = {};
const send = obj => process.stdout.write(JSON.stringify(obj) + '\n');
const logger = { warn: console.error, info: console.error, error: console.error };
function readJson(name, fallback) {
  const file = path.join(dataDir, name);
  return fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : fallback;
}
function saveJson(name, value) {
  const file = path.join(dataDir, name);
  fs.writeFileSync(file + '.new', JSON.stringify(value));
  fs.renameSync(file + '.new', file);
}
const values = new Map(Object.entries(readJson('settings.json', {})));
const storage = {
  get: (key, fallback) => values.has(key) ? values.get(key) : fallback,
  set(key, value) {
    values.set(key, value);
    saveJson('settings.json', Object.fromEntries(values));
    for (const res of subscribers) res.write('data: ' + JSON.stringify([key]) + '\n\n');
  },
};
// 每次工作区打开都是新的浏览器会话，旧文档已释放音频设备。
values.delete('player-audio-owner');
if (fs.existsSync(path.join(dataDir, 'playback.json'))) {
  const pb = readJson('playback.json', {});
  if (pb?.playing) saveJson('playback.json', {...pb, playing:false});
}
const roots = new Set(readJson('picked.json', []));
function authorized(file, audioOnly = false) {
  const real = fs.realpathSync(file);
  const permitted = [...roots].some(root => {
    const rel = path.relative(root, real);
    return !rel || (!path.isAbsolute(rel) && rel.split(path.sep)[0] !== '..');
  });
  if (!permitted || (audioOnly && !/\.(mp3|wav|flac|ogg|m4a)$/i.test(real))) throw Error('请选择音频文件或目录');
  return real;
}
const resources = {
  stat: ({path: p}) => ({exists: true, isDirectory: fs.statSync(authorized(p)).isDirectory()}),
  list: ({path: p}) => ({items: fs.readdirSync(authorized(p), {withFileTypes: true}).map(e => ({name: e.name, isDirectory: e.isDirectory()}))}),
  read: ({path: p}) => fs.promises.readFile(authorized(p, true)),
  copy: ({path: src}, {path: dest}) => {
    if (path.dirname(dest) !== path.join(dataDir, 'media')) throw Error('目标目录无效');
    return fs.promises.copyFile(authorized(src, true), dest);
  },
};
function rpc(action, args) {
  const request = randomBytes(10).toString('hex');
  send({action, request, args});
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { pending.delete(request); reject(Error('工作区没有应答')); }, action === 'pick' ? 600000 : 7500);
    pending.set(request, {action, resolve: v => { clearTimeout(timer); resolve(v); }, reject: e => { clearTimeout(timer); reject(e); }});
  });
}
const input = readline.createInterface({input: process.stdin});
input.on('close', () => process.exit());
input.on('line', line => {
  try {
    const reply = JSON.parse(line);
    const task = pending.get(reply.request);
    if (!task) return;
    pending.delete(reply.request);
    if (reply.error) return task.reject(Error(reply.error));
    if (task.action === 'pick') {
      for (const item of reply.value.resources) roots.add(fs.realpathSync(item.path));
      saveJson('picked.json', [...roots]);
    }
    task.resolve(reply.value);
  } catch (e) { logger.warn(e.message); }
});
const hosts = manifest.network.allowedHosts;
async function networkFetch(input, opts = {}) {
  let url = new URL(input);
  const timeout = AbortSignal.timeout(opts.timeoutMs || 20000);
  const signal = opts.signal ? AbortSignal.any([timeout, opts.signal]) : timeout;
  let headers = new Headers(opts.headers);
  for (let n = 0; n < 8; n++) {
    if (!['https:', 'http:'].includes(url.protocol) || url.port || url.username || url.password ||
        !hosts.some(h => h.startsWith('*.') ? url.hostname.endsWith(h.slice(1)) : h === url.hostname))
      throw Error('音源域名未获授权');
    url.protocol = 'https:';
    const res = await fetch(url, {headers, redirect: 'manual', signal});
    if (![301,302,303,307,308].includes(res.status) || !res.headers.has('location')) return res;
    if (opts.redirect === 'manual') return res;
    const next = new URL(res.headers.get('location'), url);
    await res.body?.cancel();
    if (url.origin !== next.origin) headers.delete('cookie');
    url = next;
  }
  throw Error('音源重定向过多');
}

const {registerRoutes} = await import('./' + variant + '/lib/register-routes.js');
const {createPlayerState} = await import('./' + variant + '/lib/state.js');
const routes = [];
const app = {};
for (const method of ['get','post','put','delete']) {
  app[method] = (route, fn) => {
    if (route.includes('/_probe/')) return;
    const names = [];
    const pattern = route.replace(/:(\w+)/g, (_, name) => { names.push(name); return '([^/]+)'; });
    routes.push({method: method.toUpperCase(), pattern: new RegExp('^' + pattern + '$'), names, fn});
  };
}
const ctx = {dataDir, logger, resources, storage: {global: storage}, network: {fetch: networkFetch},
  inputBanner: {set: payload => send({action:'banner', args:payload}), dismiss: () => send({action:'banner', args:{}})}};
const state = createPlayerState({storage, logger});
state.setBannerSession('drifox-workbench');
registerRoutes(app, {ctx, state});
if (variant === 'classic') {
  const {listsFor} = await import('./simple/lib/lists.js');
  app.post('/api/lists', async c => {
    const {lists,baseLists} = await c.req.json();
    return c.json({ok:true, lists:await listsFor(ctx).put(lists,baseLists)});
  });
}

async function body(req) {
  const chunks = [];
  let length = 0;
  for await (const chunk of req) {
    length += chunk.length;
    if (length > 8 * 1024 * 1024) throw Error('请求过大');
    chunks.push(chunk);
  }
  return JSON.parse(Buffer.concat(chunks).toString() || '{}');
}
const types = {'.html':'text/html', '.css':'text/css', '.js':'text/javascript', '.png':'image/png', '.json':'application/json'};
async function handle(req, res) {
  const origin = 'http://127.0.0.1:' + server.address().port;
  if (req.headers.host !== new URL(origin).host || (req.headers.origin && req.headers.origin !== origin) ||
      req.headers['sec-fetch-site'] === 'cross-site') return new Response(null, {status:403});
  const url = new URL(req.url, origin);
  if (url.pathname === '/open/' + secret) {
    res.setHeader('Set-Cookie', cookieName + '=' + secret + '; HttpOnly; SameSite=Strict; Path=/');
    return Response.redirect(origin + prefix + '/ui/index.html?hana-theme-appearance=' + (appearance === 'dark' ? 'dark' : 'light') + '&view=full&volume=' + Math.max(0,Math.min(100,playerVolume)) + '&source=' + playerSource);
  }
  const isTool = req.headers.authorization === 'Bearer ' + toolToken;
  if (isTool && variant === 'classic' && req.method === 'POST' && url.pathname === '/host/suggest') {
    const {judgeTrigger,cooldownTick} = await import('./classic/lib/auto-play.js');
    const {text} = await body(req);
    const selection = judgeTrigger({text});
    const decision = cooldownTick(cooldown,selection);
    if (!decision.allowed || (await rpc('control',{action:'status'}))?.playing) return Response.json({prompt:''});
    cooldown = decision.store;
    const topic = selection.kind === 'explicit' ? '按用户的点歌要求' : '按当前氛围「' + selection.vibe + '」和关键词「' + selection.keywords + '」';
    return Response.json({prompt:topic + '用 music_list 查看曲库，用 search_music 核实歌曲，需要时建单；只在用户要求播放时调用 play_music。'});
  }
  if (isTool && url.pathname === '/host/control' && req.method === 'POST') {
    const value = await rpc('control', await body(req));
    return Response.json(value || {error:'播放器尚未就绪'});
  }
  if (!isTool && !(req.headers.cookie || '').split('; ').includes(cookieName + '=' + secret)) return new Response(null, {status:403});
  if (url.pathname === '/host/events') {
    res.writeHead(200, {'Content-Type':'text/event-stream', 'Cache-Control':'no-store'});
    res.write(': ready\n\n'); subscribers.add(res);
    res.on('close', () => subscribers.delete(res));
    return;
  }
  if (url.pathname === '/host/call' && req.method === 'POST') {
    const {action, key, value, args} = await body(req);
    let result = null;
    if (action === 'get') result = storage.get(key, value);
    else if (action === 'set') storage.set(key, value);
    else if (['pick','external','copy','paste'].includes(action)) result = await rpc(action, args);
    else return new Response(null, {status:400});
    return Response.json({result});
  }
  if (url.pathname.startsWith(prefix + '/ui/')) {
    const name = url.pathname.slice((prefix + '/ui/').length);
    if (!['index.html','style.css','app.js','head.js','sdk.js','face-portrait.png','_build.json'].includes(name)) return new Response(null,{status:404});
    const file = name === 'sdk.js' ? path.join(import.meta.dirname, 'sdk.js') : path.join(base, 'ui', name);
    if (!fs.existsSync(file)) return new Response(null, {status:404});
    let content = fs.readFileSync(file);
    if (variant === 'classic' && name === 'sdk.js') {
      content = 'window.drifoxSavedSettings=' + JSON.stringify(storage.get('classic-browser-settings', {})) + ';\n' + content;
    }
    return new Response(content, {headers:{'Content-Type':types[path.extname(file)] + (name.endsWith('.png') ? '' : '; charset=utf-8')}});
  }
  const routePrefix = prefix + '/routes';
  if (url.pathname.startsWith(routePrefix + '/')) {
    const suffix = url.pathname.slice(routePrefix.length);
    for (const route of routes) {
      if (req.method !== route.method) continue;
      const match = route.pattern.exec(suffix);
      if (!match) continue;
      const abort = new AbortController();
      res.once('close', () => abort.abort());
      return route.fn({req: {query:k=>url.searchParams.get(k), param:k=>decodeURIComponent(match[route.names.indexOf(k)+1]),
        header:k=>req.headers[k.toLowerCase()], json:()=>body(req), raw:{signal:abort.signal}, method:req.method},
        json:(obj,status=200)=>Response.json(obj,{status}), text:(t,status=200,headers)=>new Response(t,{status,headers}),
        redirect: target => { const u = new URL(target,origin); if (!['https:','http:'].includes(u.protocol)) throw Error('链接无效'); return Response.redirect(u,302); }});
    }
  }
  return new Response(null, {status:404});
}
const server = http.createServer(async (req,res) => {
  try {
    res.setHeader('Referrer-Policy','no-referrer');
    res.setHeader('X-Content-Type-Options','nosniff');
    res.setHeader('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' https: http: data: blob:; media-src 'self' https: http: blob:; connect-src 'self' https:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'");
    const result = await handle(req,res);
    if (!result) return;
    res.writeHead(result.status, Object.fromEntries(result.headers));
    if (result.body) await pipeline(Readable.fromWeb(result.body),res);
    else res.end();
  } catch(e) {
    if (res.destroyed) return;
    if (!res.headersSent) res.writeHead(500, {'Content-Type':'application/json'});
    res.end(JSON.stringify({error:e.message}));
  }
});
const sessionFile = path.join(root, 'session.json');
process.on('exit', () => {
  try { if (JSON.parse(fs.readFileSync(sessionFile)).token === toolToken) fs.unlinkSync(sessionFile); } catch {}
});
server.listen(0, '127.0.0.1', () => {
  const port = server.address().port;
  fs.writeFileSync(sessionFile + '.' + process.pid, JSON.stringify({port, id, token:toolToken}), {mode:0o600});
  fs.renameSync(sessionFile + '.' + process.pid, sessionFile);
  send({action:'ready', url:'http://127.0.0.1:' + port + '/open/' + secret});
});
