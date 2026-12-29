"""只适配托管版本，把世界运行状态和模型授权分开。"""

# 小镇的标记只用于调度活动。请求仍须在宿主通过临时凭据、权限和额度校验。
MODE = """
export const drifoxChat = mutation({
  args: { enabled: v.boolean() },
  handler: async (ctx, { enabled }) => {
    const { worldStatus } = await getDefaultWorld(ctx.db);
    await ctx.db.patch(worldStatus._id, { drifoxChat: enabled });
  },
});
"""

STATUS = """{!town ? '正在连接小镇…' :
            town.status === 'stoppedByDeveloper' ? '已暂停 · 点下方「继续」恢复居民活动' :
            town.status === 'inactive' ? '正在唤醒居民…' :
            town.drifoxChat ? 'AI 对话已开启 · 加入后点居民聊天' :
            '本地活动中 · 在 DriFox 点「连接模型」开启 AI 对话'}"""

RESIDENTS = """<div className="flex flex-col gap-3">
        <h2 className="text-xl">小镇居民</h2>
        <p>点击名字，在地图上找到居民。</p>
        {players.filter(p => !p.human).map(p => {
          const activity = p.activity && p.activity.until > Date.now() ? p.activity.description : '';
          const state = frozen ? '已暂停' : game.world.playerConversation(p) ? '交谈中'
            : p.pathfinding ? '走动中' : activity === 'gardening' ? '园艺'
            : activity === 'reading a book' ? '读书' : activity === 'daydreaming' ? '发呆' : '休息';
          return <button key={p.id} type="button"
            className="flex items-center justify-between gap-2 text-left p-2 bg-brown-900 hover:text-white"
            onClick={() => setSelectedElement({kind: 'player', id: p.id})}>
            <span>{game.playerDescriptions.get(p.id)?.name}</span>
            <span className="text-sm">{state}</span>
          </button>;
        })}
      </div>"""

# 模型断开或额度用尽时也要回收原版操作，否则居民会等满两分钟。
PATCHES = {
    'convex/aiTown/schema.ts': [
        ('    isDefault: v.boolean(),', '    isDefault: v.boolean(),\n    drifoxChat: v.optional(v.boolean()),'),
    ],
    'convex/testing.ts': [
        ('export const resume = mutation({', MODE + '\nexport const resume = mutation({'),
    ],
    'convex/aiTown/agentOperations.ts': [
        ('    await rememberConversation(', """    const town = await ctx.runQuery(api.world.defaultWorldStatus, {});
    if (town?.drifoxChat) await rememberConversation("""),
        ("""    );
    await sleep(Math.random() * 1000);
    await ctx.runMutation(api.aiTown.main.sendInput, {
      worldId: args.worldId,
      name: 'finishRememberConversation',""",
         """    ).catch(() => console.warn('本次对话未生成记忆。'));
    await sleep(Math.random() * 1000);
    await ctx.runMutation(api.aiTown.main.sendInput, {
      worldId: args.worldId,
      name: 'finishRememberConversation',"""),
        ('    const text = await completionFn(', """    const town = await ctx.runQuery(api.world.defaultWorldStatus, {});
    const text = town?.drifoxChat ? await completionFn("""),
        ("""      args.otherPlayerId as GameId<'players'>,
    );""", """      args.otherPlayerId as GameId<'players'>,
    ).catch(() => null) : null;"""),
        ("""      text,
      messageUuid: args.messageUuid,
      leaveConversation: args.type === 'leave',""",
         """      text: text || (town?.drifoxChat ? '【系统】模型没有回复，请检查 DriFox 模型或剩余次数。'
                                     : '【系统】请在 DriFox 的 AI 小镇页连接模型后再聊天。'),
      messageUuid: args.messageUuid,
      leaveConversation: !text || args.type === 'leave',"""),
        ('      if (recentActivity || justLeftConversation) {',
         '      if (!agent.lastInviteAttempt || recentActivity || justLeftConversation) {'),
        ('until: Date.now() + activity.duration,',
         'until: Date.now() + Math.floor(activity.duration * (0.15 + Math.random() * 0.2)),'),
        ('      justLeftConversation || recentlyAttemptedInvite\n',
         '      justLeftConversation || recentlyAttemptedInvite || !(await ctx.runQuery(api.world.defaultWorldStatus, {}))?.drifoxChat\n'),
        ('candidates.push({ id: otherPlayer.id, position });',
         'candidates.push({ id: otherPlayer.id, position: otherPlayer.position });'),
    ],
    'convex/aiTown/agentInputs.ts': [
        ('      if (args.invitee) {', '''      // 未邀请到其他居民也要遵守邀请冷却，避免每帧重复调度。
      if (!args.destination && !args.activity) agent.lastInviteAttempt = now;
      if (args.invitee) {'''),
        ('        agent.lastInviteAttempt = now;\n', ''),
        ('        Conversation.start(game, now, player, invitee);',
         '        if (Conversation.start(game, now, player, invitee).conversationId) delete player.pathfinding;'),
    ],
    'src/App.tsx': [
        ("import { useState } from 'react';", """import { useState } from 'react';
import { useQuery } from 'convex/react';
import { api } from '../convex/_generated/api';"""),
        ('export default function Home() {', '''export default function Home() {
  const town = useQuery(api.world.defaultWorldStatus);'''),
        ('A virtual town where AI characters live, chat and socialize.', STATUS),
    ],
    'src/components/FreezeButton.tsx': [
        ('        className="hidden lg:block"', '        className="shrink-0"'),
        ('import Button from', "import star from '../../assets/star.svg';\nimport Button from"),
        ('imgUrl="/assets/star.svg"', 'imgUrl={star}'),
        ("{frozen ? 'Unfreeze' : 'Freeze'}", "{frozen ? '继续' : '暂停'}"),
    ],
    'src/components/Game.tsx': [
        ('                    game={game}', '                    game={game}\n                    focusId={selectedElement?.id}'),
    ],
    'src/components/PixiGame.tsx': [
        ('  setSelectedElement: SelectElement;', '  setSelectedElement: SelectElement;\n  focusId?: string;'),
        ('  // Zoom on the user’s avatar when it is created', '''  useEffect(() => {
    const target = players.find(p => p.id === props.focusId);
    if (!target || !viewportRef.current) return;
    viewportRef.current.animate({
      position: new PIXI.Point((target.position.x + 0.5) * tileDim, (target.position.y + 0.5) * tileDim),
      scale: 1.5,
    });
  }, [props.focusId]);'''),
    ],
    'src/components/PlayerDetails.tsx': [
        ('  if (!playerId) {', '''  const town = useQuery(api.world.defaultWorldStatus);
  const frozen = town?.status === 'stoppedByDeveloper';
  if (!playerId) {'''),
        ('''<div className="h-full text-xl flex text-center items-center p-4">
        Click on an agent on the map to see chat history.
      </div>''', RESIDENTS),
        ('{canInvite && (', '''{canInvite && !town?.drifoxChat && <p>在 DriFox 顶部点「连接模型」即可交谈。</p>}
      {canInvite && town?.drifoxChat && !frozen && ('''),
        ('<span>Start conversation</span>', '<span>发起交谈</span>'),
        ('<span>Waiting for accept...</span>', '<span>等待接受邀请…</span>'),
        ('<span>Walking over...</span>', '<span>正在走近…</span>'),
    ],
    'src/components/buttons/InteractButton.tsx': [
        ("{isPlaying ? 'Leave' : 'Interact'}", "{isPlaying ? '离开' : '加入'}"),
    ],
}


def adapt(root):
    """固定版本逐处校验，全部匹配后才写入，保留用户存档和其他改动。"""
    if (root / '.drifox-managed').read_text().strip() != 'ai-town':
        raise RuntimeError('只能适配由插件安装的小镇。')
    pending = {}
    for name, changes in PATCHES.items():
        path = root / name
        before = current = path.read_text(encoding='utf-8')
        for old, new in changes:
            if new and new in current:
                continue
            if current.count(old) != 1:
                if not new and old not in current:
                    continue
                raise RuntimeError(f'小镇版本不匹配，未写入文件。请检查 {name}。')
            current = current.replace(old, new)
        if current != before:
            pending[path] = current
    for path, current in pending.items():
        path.write_text(current, encoding='utf-8')
