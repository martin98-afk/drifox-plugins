// 仅管理独立安装副本。Convex 与 Vite 共用宿主分配的进程组。
const { spawn } = require('node:child_process')
const fs = require('node:fs')
const path = require('node:path')
const [web, backend] = process.argv.slice(2)
const url = 'http://127.0.0.1:' + backend
const home = path.resolve('../convex-home')
fs.mkdirSync(home, { recursive: true })
const env = { ...process.env, HOME: home, USERPROFILE: home,
  NO_PROXY: '127.0.0.1,localhost,::1', CONVEX_AGENT_MODE: 'anonymous', CONVEX_DISABLE_LOCAL_DASHBOARD: '1',
  CONVEX_DISABLE_BIG_BRAIN: '1' }
delete env.DRIFOX_CHAT_TOKEN
delete env.DRIFOX_CHAT_URL
const cli = 'node_modules/convex/bin/main.js'
const db = spawn(process.execPath, [cli, 'dev', '--typecheck', 'disable', '--tail-logs', 'disable',
  '--local-cloud-port', backend, '--local-site-port', String(Number(backend) + 1)],
  { env, stdio: ['ignore', 'pipe', 'pipe'] })
let webServer
let starting = false
let output = ''
function stop() {
  webServer?.kill()
  if (db.exitCode === null && !db.signalCode) db.kill('SIGINT')
  else process.exit(1)
}
db.on('exit', stop).on('error', stop)
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, stop)
async function init() {
  const local = JSON.parse(fs.readFileSync('.convex/local/default/config.json', 'utf8'))
  if (!local.adminKey || Number(local.ports.cloud) !== Number(backend)) throw Error('local deployment')
  const vars = {
    LLM_API_URL: process.env.DRIFOX_CHAT_URL, LLM_API_KEY: process.env.DRIFOX_CHAT_TOKEN,
    LLM_MODEL: 'drifox-current', LLM_EMBEDDING_MODEL: 'drifox-local'
  }
  const changed = await fetch(url + '/api/update_environment_variables', {
    method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: 'Convex ' + local.adminKey },
    body: JSON.stringify({ changes: Object.entries(vars).map(([name,value]) => ({ name,value })) }),
    redirect: 'error', signal: AbortSignal.timeout(15000)
  })
  if (!changed.ok) throw Error('local backend configuration: ' + changed.status)
  async function call(name, args = {}, kind = 'mutation') {
    const response = await fetch(url + '/api/' + kind, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: name, args, format: 'json' }), redirect: 'error',
      signal: AbortSignal.timeout(20000)
    })
    const result = await response.json()
    if (result.status !== 'success') throw Error('world init: ' + name)
    return result.value
  }
  await require('./world.cjs')(call)
  webServer = spawn(process.execPath, ['node_modules/vite/bin/vite.js', 'preview',
    '--host', '127.0.0.1', '--port', web, '--strictPort'], { env, stdio: 'ignore' })
  webServer.on('exit', stop).on('error', stop)
}
function ready(chunk) {
  if (starting) return
  output = (output + chunk.toString()).slice(-8192)
  if (output.includes('Convex functions ready')) {
    starting = true
    init().catch(error => { console.error(error.message); stop() })
  }
}
db.stdout.on('data', ready)
db.stderr.on('data', ready)
setTimeout(() => { if (!webServer) stop() }, 12 * 60 * 1000).unref()
