# goal — 目标模式

给当前会话设一个带可验证终点的目标，之后每轮回答结束自动续跑，直到目标达成、判定阻塞或预算耗尽。对应 Codex CLI 的 `/goal`。

## 用法

```
/goal 完成登录模块迁移，所有 auth 测试通过，lint 无报错
/goal                # 查看当前目标状态
/goal pause          # 暂停，不再自动续跑
/goal resume         # 恢复推进
/goal clear          # 放弃目标
```

也可以直接让模型调用三个工具：

| 工具 | 作用 |
|---|---|
| `create_goal(objective, token_budget?, max_turns?)` | 建立目标并开始推进；已有未完成目标时失败 |
| `get_goal()` | 读取状态、轮次、累计 token（估算）、剩余预算 |
| `update_goal(status)` | `active` / `paused` / `complete` / `blocked` / `cleared` |

## 运行机制

1. `create_goal` 把目标写进 `<app_data>/plugin_data/goal/<session_key>.json`，状态 `active`。
2. 每轮回答结束（`Stop`，且原因 `completed`）时，hook 判断目标仍 `active` 且未超预算，就用 `session.send(ephemeral=True)` 排下一轮。`ephemeral` 保证续跑提示不写会话、不渲染气泡。
3. 续跑提示携带目标原文 + 四段判定纪律：进度判定、保真、完成审计、阻塞审计。这部分是从 Codex CLI 的 `goals/continuation.md` 改写来的，用来压住「目标越做越小」「测试绿就算完成」两类退化。
4. 轮次或 token 预算耗尽时置 `budget_limited`，并用 Stop hook 的一次性注入让模型自己收尾汇报，不再开新轮。

## 预算口径

- `max_turns`：默认 60，硬闸，防无限空转。
- `token_budget`：按「上下文 token 增量」累加估算，不是服务商账单值。压缩导致上下文回落时不倒扣。

## 边界与已知限制

- 目标按会话隔离；切会话不会带着目标走。
- 子智能体的轮次不参与续跑（目标是会话级动作）。
- 用户取消（Esc）当轮不续跑，目标保持 `active`，下一轮结束时继续。
- 续跑提示以 `ephemeral` 发送，会话历史里看不到，切走再切回不会重建这些气泡。
- 同一会话两次续跑最小间隔 30 秒；入队失败会撤回轮次计数，下一轮重试。

## 依赖

- 宿主需提供 `session.send`（支持 `ephemeral`）与 `storage.data_dir` 能力。
- 需要 `Stop`、`PostToolUse` hook 事件。

## 许可证

MIT
