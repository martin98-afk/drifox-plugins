# 智能伙伴

在 DriFox 侧栏点击「智能伙伴」即可显示桌宠，再点击收起。单击桌宠会挥手并唤回主窗口，双击跳跃，拖动时向移动方向跑，待机时会看向附近的鼠标。

## 会话通知

会话气泡和快捷聊天优先居中显示在桌宠正上方；靠近屏幕左右边缘时平移到可见范围，上方放不下时依次尝试下方和侧面。活动栈默认展开，按窗口和会话显示标题、状态图标和最近活动。标题前只占 16px：绿色勾表示已完成，橙色惊叹号表示待回答、待审批或失败，蓝色圆点表示运行中或检查中，灰色空心圆表示已停止或可恢复；待处理卡片边框转为警示色。待回答与待审批直接在卡片上给出操作：单问题单选时列出选项，一点即答；审批显示工具名与「允许一次」「拒绝」。多问题、多选或需自由输入时点「展开回答」打开完整表单。默认两行文字占满胶囊，鼠标移入或用 Tab 聚焦后，右侧显示追问与停止按钮，卡片右上角出现关闭按钮。展开追问时会适度加宽。点击标题可恢复对应标签或重开已保存的会话。点击 ↩ 在该气泡里追问、添加附件、回答问题或处理审批。■ 停止该会话，× 关闭这条通知。多条通知时，点击圆形箭头可收成一摞。最新活动在最前面，后面最多露出两层胶囊边缘。点击露出的边缘或展开箭头可查看全部通知。启动时只为正在回复或等待处理的会话显示通知。新建、切换、恢复空闲标签和回放已完成的历史活动仅更新会话列表。右键桌宠可打开完整的会话列表，查看历史、管理静音或开始新聊天。

通知依赖主程序的 `conversation.activity`。打开来源使用 `session.focus`，唤回主窗口使用 `window.focus_main`。发送、停止、提问和审批均携带来源会话身份。每个会话保留最近 24 条摘要，宿主的事件回放最多 200 条。

## 我的智能伙伴

进入「设置 → 插件 → 智能伙伴 → 配置」。角色网格和桌宠气泡跟随主程序的界面字体、字号和主题，窄窗口会自动减少角色列数。在角色网格中点击 Null Signal、DeepSeek Whale、Boba、Capybara、Noir Webling、Wangcai、Tiko、Goose、Kaka 或 Mallow 可立即换装。显示倍率、活动跟随、手动动作、置顶、穿透、通知数、按需唤醒和 Windows 全局快捷键都在同一张 schema 配置表单中保存。

- **导入**支持本地 PNG、WebP 或 Codex 兼容的 `pet.json`。基础动作图集为 1536 × 1872（8 列 9 行），带鼠标注视的版本为 1536 × 2288（8 列 11 行），每格 192 × 208，两种尺寸都可作为内置或导入角色使用，只有 11 行图集启用鼠标注视。旧版保存的图集路径继续生效。
- **刷新**读取 `~/.drifox/pets/*/pet.json` 和 `$CODEX_HOME/pets/*/pet.json`（默认 `~/.codex/pets/`）。角色库也会记住从其他目录导入的文件，切换角色或重启后仍可选择。请保留这些文件的原路径。
- **创建智能伙伴**会把调用 `create-companion` 技能的草稿追加到当前会话输入框。写下角色设想并发送，完成后刷新角色库即可选用。图集与清单格式见 [创建桌宠技能](skills/create-companion/SKILL.md)。

## 素材来源与许可

内置角色中 Null Signal 取自本机 Codex Windows 26.1120.6357.0 的 v7 图集，其余来自 [Petdex](https://petdex.dev) 社区投稿：Boba 与 Noir Webling（railly）、Capybara（gitcjp）、Wangcai（boxu-openai）、Tiko（huigegood）、Goose（duxphp）、Kaka（nxdbxd）、Mallow（Aidil）。图集重新压成 WebP（quality 90），未改画面。插件代码采用 GPL-3.0-or-later，社区图集的再分发授权以各自投稿页为准，作者要求下架时会移除对应文件。

DeepSeek Whale 图集来自 [voyid/codex-pet-deepseek-whale](https://github.com/voyid/codex-pet-deepseek-whale) 的 `pets/deepseek`（1536 × 2288，11 行），角色素材源自 [keleus/deepseek-pet](https://github.com/keleus/deepseek-pet)，MIT License，Copyright (c) 2026 keleus。为非官方粉丝作品，「DeepSeek」名称与标识归杭州深度求索所有。
