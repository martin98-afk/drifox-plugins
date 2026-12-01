# 更新日志
本文件记录 chat-companion 插件的变更。格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，
版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [0.5.7] - 2026-12-02
### 新增
- 内置角色补回路飞与空洞骑士，取自 Petdex 的 `pet-6aeae39c...`（dx d.）与 `hollow-knight-petdex`（kyousuke927），都是 1536 × 2288 的 11 行图集，带 16 方向注视。

## [0.5.6] - 2026-12-02
### 变更
- 内置角色回滚到 Codex 八只：Codex、Dewey、Fireball、Hoots、Rocky、Seedy、Stacky、BSOD。上一版换上的知名 IP 帧间衔接生硬，动起来一顿一顿，只保留了 DeepSeek 鲸鱼娘。Null Signal 不变。

## [0.5.5] - 2026-12-02
### 新增
- `create-companion` 技能新增「质量评估」：实测尺寸与行数、逐行有效帧数、动作带拼图、帧间跳变、边缘质量五步，并记下 Petdex 的 `spriteVersionNumber` 经常标错、9 行图集没有注视帧这两个坑。

## [0.5.4] - 2026-12-02
### 变更
- 内置角色换成九只知名 IP：哆啦A梦、奶龙、DeepSeek 鲸鱼娘、初音未来、悟空、明日香、佐助、空洞骑士、路飞，Null Signal 保留。全部为 1536 × 2288 的 11 行图集，鼠标靠近都有 16 方向注视。
- 素材来自 Petdex 社区投稿，作者与 IP 归属写进 README；同人图仅供个人使用。

## [0.5.3] - 2026-12-01
### 变更
- 快捷聊天窗口随宿主字号缩放，聊天区、输入框和会话下拉统一为圆角卡片样式；会话下拉只列当前打开的会话，不再出现已关闭的旧会话。
- 状态图标切换时做 180ms 交叉淡化，追问与停止按钮移到卡片右下角，避开标题行。
- 通知卡不再提供关闭按钮，收起操作统一走「快捷追问」与「停止」。

## [0.5.2] - 2026-12-01
### 变更
- 内置角色换掉原来 8 套 Codex 素材，改用 Petdex 社区热门宠物：Boba、Capybara、Noir Webling、Wangcai、Tiko、Goose、Kaka、Mallow，Null Signal 与 DeepSeek Whale 保留。图集重压为 WebP quality 90，`assets` 从 11 MB 降到 5.7 MB。
- 内置素材不再假定 11 行：1536 × 1872 的 9 行图集与 1536 × 2288 的 11 行图集都按实际尺寸识别，只有 11 行图集启用鼠标注视。

### 新增
- `create-companion` 技能补充 Petdex 搜索与安装流程：全量清单接口、关键词搜索与分页、安装到 `~/.drifox/pets/`，以及帧数和版权核对。

### 修复
- 旧配置指向已下线的预设（例如 `preset:fireball`）时，每次启动都弹「伙伴加载失败」，现在静默退回 Null Signal。

## [0.5.1] - 2026-12-01
### 新增
- 内置角色新增 DeepSeek Whale：1536 × 2288 的 11 行图集，九行动作与 16 方向注视全部可用。图集由 [voyid/codex-pet-deepseek-whale](https://github.com/voyid/codex-pet-deepseek-whale) 的 Codex 格式包转成 WebP，角色素材源自 [keleus/deepseek-pet](https://github.com/keleus/deepseek-pet)（MIT）。

## [0.5.0] - 2026-12-01
### 新增
- 活动通知卡片不再用文字徽标占位，标题行前只留 16px 状态图标：绿色勾表示已完成，橙色惊叹号表示待回答、待审批或失败，蓝色圆点表示运行中或检查中，灰色空心圆表示已停止或可恢复；待处理卡片边框同时转为警示色。标题宽度基本回到无徽标时的水平。
- 关闭按钮改为卡片右上角悬浮，鼠标移入才出现，不再占用行内按钮的位置。
- 提问与审批在通知卡上直接给出操作：单问题单选时列出前两个选项一键作答，审批显示工具名与「允许一次／拒绝」；多问题、多选或需要自由输入时保留「展开回答」打开完整表单。提交失败会通过宿主通知提示请求已失效。

### 修复
- 右键菜单看不出「显示活动通知」「窗口置顶」当前是否生效：普通 `RoundMenu` 的 item delegate 不绘制勾选状态，改用 `CheckableMenu` 的 CHECK 指示器。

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
