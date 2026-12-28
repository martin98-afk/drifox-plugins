# 星际观测站（event-deck）

把 DriFox 当前对话窗口换成飞船驾驶台：在驾驶台里向当前会话发送消息，回复到达时星图、事件视界和航行日志随之变化。

## 使用

1. 在 DriFox 插件市场安装并启用「星际观测站」。
2. 在聊天窗口输入区点击「星际观测站 ↗」进入驾驶台，或输入 `/orion` 打开 / 关闭。
3. 驾驶台接管当前会话：
   - 输入框回车发送，`Shift+回车`换行；「＋ 附件」先输入消息再选文件发送；
   - 回复期间发送按钮变为停止，点击可停止本次生成；
   - 「翻转视角」「靠近黑洞」「启动跃迁」切换星图姿态与特写；
   - 「返回对话 ↗」退出驾驶台回到原窗口。

## 依赖

- DriFox 0.8.0+（使用 `service.desktop-studio:layout` 与 `session.active` 能力）。
- 前置插件 `python-runtime`（清单已声明，市场安装时会自动先装）提供 Python 3.14。
- 星图由独立的 Python 子进程通过 OpenGL 渲染，需要 `moderngl` 与 `numpy`
  （已写入清单 `dependencies.pip`，随市场安装包分发）。
  也可通过环境变量 `DRIFOX_DEMO_PYTHON` 或 `DRIFOX_EVENT_DECK_PYTHON` 指定自己的 Python 环境。
- macOS 上 `moderngl` 上游只提供 Apple Silicon（arm64）wheel。
- 需要可用的 OpenGL 3.3 上下文。

## 许可

GPL-3.0-or-later
