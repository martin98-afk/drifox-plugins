# 更新日志
本文件记录 chat-companion 插件的变更。格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，
版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [0.4.4] - 2026-12-01
### 修复
- 热重载后桌宠在屏幕上重复出现两个完全相同的伙伴：伙伴窗口的存活状态原先只记在 `ui/pet.py` 的模块级 `_window` 上，热重载换掉整代模块后新模块判空必然再造一份，而旧窗口（连同挂在 `QApplication` 上的事件过滤器、`applicationStateChanged`、`screenAdded/Removed`、各屏 `availableGeometryChanged` 连接）仍在跑。现改用 `QApplication` 上的属性做跨代际登记，`companion_window()` 先认回存活窗口，`close_companion()` 走新增的 `release()` 断开应用级连接后销毁；配置项同步改为只作用于已存在的窗口（只有「显示伙伴」开关会按需建窗）。

## [0.4.3] - 2026-12-01
### 修复
- 伙伴可以被拖到屏幕可视区之外、松手后再也找不回来：拖拽过程中实时把窗口夹在光标所在显示器的可用区域内，跨屏仍可拖过去；显示器增删或分辨率变化后自动拉回可视区。
- macOS 上「窗口置顶」盖不住其他应用窗口，切 Space 或进全屏应用后伙伴留在原桌面：新增 `ui/native.py`，用 ctypes 直调 libobjc 把伙伴、通知栈和快捷聊天窗的 NSWindow 抬到 statusBar 层级并开启 canJoinAllSpaces；Qt 每次改 window flag 都会重设层级，因此在显示、改标志、打开浮层后都重新钉一次。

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
