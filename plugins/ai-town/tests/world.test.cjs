const { test } = require('node:test')
const assert = require('node:assert/strict')
const startWorld = require('../ui/world.cjs')

function fixture(status, advance = true) {
  let world = status && {worldId: 'w', status}
  let clock = 0
  const calls = []
  async function call(name, args, kind) {
    if (kind === 'query') {
      if (name === 'world:defaultWorldStatus') return world
      assert.equal(name, 'world:worldState')
      assert.equal(args.worldId, 'w')
      if (advance) clock++
      return {engine: {currentTime: clock, running: true}, world: {agents: clock > 2 ? ['a'] : []}}
    }
    calls.push(name)
    if (name === 'testing:drifoxChat') assert.deepEqual(args, {enabled: false})
    if (name === 'init') {
      assert.equal(args.numAgents, 4)
      world = {worldId: 'w', status: 'running'}
    }
  }
  return {calls, run: () => startWorld(call, async () => {})}
}

test('初建世界只创建一批居民', async () => {
  const town = fixture()
  await town.run()
  assert.deepEqual(town.calls, ['init'])
})

test('旧存档重新调度运行任务，启动时不授权模型', async () => {
  for (const status of ['stoppedByDeveloper', 'inactive', 'running']) {
    const town = fixture(status)
    await town.run()
    assert.deepEqual(town.calls, ['testing:drifoxChat',
      ...(status === 'running' ? ['testing:stop'] : []), 'testing:resume', 'init'])
  }
})

test('状态标记运行但时钟没有变化，禁止误报已就绪', async () => {
  await assert.rejects(fixture('running', false).run(), /时钟未推进/)
})
