# 棱镜 · Prism for DriFox

这是 DriFox 的非官方社区插件。它直接在现有 Qt 主窗口的背景、侧栏、消息气泡、输入框和发送键上绘制，不创建新的聊天页。保留现有会话、编辑器、模型选择、发送停止和消息正文渲染。

## 使用

- 点击窗口右上角棱镜，或按 Alt + Shift + P（macOS 为 Option + Shift + P）。按 1 到 5 切换面板，按 Esc 收起。拖动左边缘调宽，双击恢复 424 px。固定面板时，空间足够才为对话让位。
- 默认使用原版极光流光视频和演示参数。明暗跟随 DriFox，在外观里分别选择黑曜或暖炭、冷晶或暖白。智能取色读取壁纸缩略图，强调色也可手动选取。
- 壁纸含六幅风景、极光视频和纯色。可导入本机图片或静音视频，保留 16 条路径。移除不会删除源文件。编解码取决于本机 Qt 和系统，失败时显示静态预览。
- 顺滑和灵动启用平滑光标。组合输入和选区使用原生光标。任务动效依据发送键状态，用量依据 DriFox 的上下文圆环，缺少数据时不显示。点击伙伴互动，拖动移动，双击归位。
- 外观里的字符波纹可选择关闭、新对话或全部，强度、速度和半径独立调节。默认仅在新对话显示。打字会带起一道波纹。旧版关闭波纹的设置会保留。
- 静置 5 秒后暂停视频，波纹约每秒局部刷新 6 次。切换窗口时暂停可单独关闭。动效关闭时保留静态字符。视频帧上限默认 20 fps，实际帧率还受动效档位、视频源和机器负载限制。
- 系统页可恢复演示参数或暂时关闭。完全恢复原界面可在 DriFox 插件管理中停用棱镜。偏好单独保存在当前实例数据目录下的 plugin_data/prism/settings.json。插件本身不联网。

## 兼容性与边界

适用于具有 chat_window_snapshot 的 DriFox Qt 桌面前端。通过注册与卸载接口、SDK 主题信息和局部 Qt 事件过滤器工作。各个表面依赖 DriFox 对应的控件名称和层级，宿主布局更名或用户替换标准模块后，部分效果可能失效。插件不写宿主源码，也不改动内置主题。仅装到数据目录的 plugins/prism，保留隐藏的 .drifox-plugin 目录。

这是 Qt 适配。独立网页、Servo 正文、设置页和其他插件内部使用各自样式。未移植 Codex 的用量热力图、实时 TPS、Wallpaper Engine、完整伙伴行为和跨明暗模式写入。伙伴像素图与玻璃绘制为本地实现。

## 来源与变更

2027-01-01 · 1.0.1 · 修复波纹静置冻结，新增波纹与视频控制，减少绘制范围和频率。

2027-01-01 · 1.0.0 · DriFox Community

原始项目 [Obsidian Prism](https://github.com/RMvdesi/obsidian-prism) 作者 RMvdesi 及贡献者。参考 [Codex Prism](https://github.com/XiGuaOhh/codex-prism/tree/264df425111f8fb171f2e2a4e80f5d7be1543852) 作者 XiGuaOhh 及贡献者。与上述作者及 OpenAI 无官方关联。

极光视频与预览来自该版本 assets/spectrum。六幅 WebP 由上游原始 scenes.js 在本地按 aurora、ember、moon、mist、dune、lagoon 的顺序运行 sceneImage(id,true) 生成，原始绘制源码附在 assets 目录。四组基础配色来自 native-theme.js。其余界面和控制逻辑使用 PyQt5 重新实现。未引入上游注入器、守护进程或网络服务。

本插件按 GPL-3.0-only 提供，源码随包附带。详见 LICENSE、NOTICE 和 THIRD_PARTY_NOTICES.md。
