// 引擎的运行标志会持久化，推进时间的定时任务不会随进程一起恢复。
const { setTimeout } = require('node:timers/promises')

module.exports = async function startWorld(call, delay = setTimeout) {
  const world = await call('world:defaultWorldStatus', {}, 'query')
  if (world) {
    await call('testing:drifoxChat', {enabled: false})
    if (world.status === 'running') await call('testing:stop')
    await call('testing:resume')
  }
  await call('init', {numAgents: 4})
  const {worldId} = world || await call('world:defaultWorldStatus', {}, 'query')
  const state = () => call('world:worldState', {worldId}, 'query')
  const first = (await state()).engine.currentTime
  for (let i = 0; i < 20; i++) {
    await delay(300)
    const {engine, world} = await state()
    if (engine.running && engine.currentTime > first && world.agents.length) return
  }
  throw Error('小镇时钟未推进或居民尚未加入')
}
