# 目标模式 0.2.0

依赖支持 session_event 的 DriFox 桌面宿主，升级后重启。运行时、持久化、命令处理、用量口径、提示和工具权限都在本插件。旧版 Stop 和 PostToolUse 钩子已移除。

- `/goal 完成迁移并通过 auth 测试`：建立目标。`/goal --budget=50000 目标原文` 可指定总额度。
- `/goal`：查看当前会话目标、状态、续跑轮次及用量，不向模型发请求。
- `/goal pause`：停止自动续跑，不强杀已发出的请求。`/goal resume`：恢复暂停、阻塞或服务商限额解除后的目标。
- `/goal budget 80000`：调整总预算。耗尽后用 `/goal resume 80000` 增加总额度并恢复，或 `/goal resume none` 取消限制。
- `/goal edit 新目标原文`：修改未完成目标，保留计量和预算，原轮次不得按旧目标提交完成。
- `/goal clear`：移除目标，保留会话消息。已完成目标可直接建立新目标。

模型可调用 create_goal、get_goal、update_goal。更新只接受 complete、blocked、paused。会话空闲并且用户消息与窗口动作已处理后才启动内部请求；目标原文通过独立的不可信上下文传入。无固定 30 秒冷却或 60 轮上限。完成和阻塞审计依赖模型执行。Esc 打断当前轮，需要持续停用请暂停目标。

主请求和内置子代理按服务商返回的非缓存输入加输出计量。缺失用量不猜测，预算可能在请求结束时超出。预算耗尽且仍有工具调用时，拦下调用并在同一轮注入收尾提示，不再自动续跑。budget_limited 表示目标预算用完，usage_limited 表示服务商用量限制，其他终止错误进入 blocked。

数据存于 `<app_data>/plugin_data/goal/goals.sqlite3`。兼容旧 JSON，不改写旧文件。旧 active 目标先暂停，历史估算单列，恢复后按新口径计量。
