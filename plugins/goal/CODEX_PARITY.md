# Goal 行为对照

参考 `openai/codex@cc02805fc5bdf6690c3aae14678d5785c55909f8`，源码 `codex-rs/ext/goal/src/` 与 `codex-rs/state/src/runtime/goals.rs`。三份模板来自该提交的 `codex-rs/ext/goal/templates/goals/`，按上游 Apache-2.0 许可保留原文。原文件 SHA-256：

- `continuation.md`：`b7bffaa7c13d8b6a8cfdb8a0fb5a3ca1ed8e2bec23d1d35da44a9ae921b2f68d`
- `budget_limit.md`：`ebac90ff1fc825baf3003875ea8a1e3de495f4a93bbf8fdd066b594595d358aa`
- `objective_updated.md`：`a9752da8f38e7a8f11f3cda0d8751894bd0c837cca61d697cdf46b55333b77d6`

## 运行契约

- `steering.rs`：内部请求沿用会话和压缩历史，模板与不可信 `goal_objective` 分开。预算和编辑模板对目标做 XML 转义、单次插值。宿主只在请求层编码上下文，不新增用户历史。
- `extension.rs`：目标运行时归插件所有。插件工具元数据声明命令名，宿主校验函数命令的注册来源、能力和监听器身份。窗口动作与用户排队优先，延迟发送、预处理及启动时复核票据。卸载后旧监听器不能继续派发。
- `accounting.rs`：服务商每次请求的最终用量按非缓存输入加输出汇总，自动轮空响应或中断且无活动、执行不可用分别累计三轮。会话、目标、恢复代次和主轮身份隔离过期写入，子轮只能记账。活跃主轮以单调时钟累计整秒。
- `tool.rs`：模型只能提交 complete、blocked、paused。预算耗尽优先于暂停和阻塞。用户可编辑、暂停、恢复、清除和调整预算。工具返回 goal、remainingTokens、completionBudgetReport。

## 仍有差异

Codex 在工具完成时结算并注入预算提示；这里在请求返回时先结算，拦截超额工具，在当前 worker 的下一请求注入一次预算提示。自然结束不另开预算轮。DriFox 无原生 AdditionalContext 类型，传输层用两个用户级上下文片段表达，不提升权限。请求计量按 worker 顺序号去重，不提供跨进程请求重放保证。时间不含两轮之间的空闲期。未校验 CLI、跨进程并发恢复、所有传输协议和真实模型行为，不能据模拟测试声称完全等价。

测试：宿主虚拟环境下将宿主根及 deps、deps/win32 加入 PYTHONPATH，运行 `python -m pytest -q tests/test_goal_runtime.py tests/test_goal_host.py`。
