# 更新日志
本文件记录 chat-companion 插件的变更。格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，
版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [0.4.2] - 2026-12-01
### 修复
- 已关闭的会话仍保留活动通知：会话关闭、同窗口切换或从会话列表消失时，同步移除它的通知卡片。

## [0.4.1] - 2026-12-01
### 修复
- 右键菜单弹出后立即消失：qfluentwidgets 的 `RoundMenu.exec` 是非阻塞的，移除紧随其后的 `deleteLater`，改为复用同一个菜单实例。

## [0.4.0] - 2026-12-01
### 修复
- macOS 上主窗口最小化或切到其他应用后伙伴窗口跟着消失：为伙伴、通知栈和快捷聊天窗口设置 `WA_MacAlwaysShowToolWindow`，保持桌面常驻。

### 新增
- 双击桌宠在跳跃后唤回主窗口。
- 右键菜单增加「显示主窗口」。

### 变更
- 显示倍率下限从 65% 降到 30%。
- 右键菜单改用 qfluentwidgets 的 RoundMenu，跟随宿主主题。

## [0.3.3] - 2026-11-30
### 新增
- 首个版本：透明桌宠、跨会话通知栈、快捷追问与就地审批。
