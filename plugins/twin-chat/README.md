# twin-chat — 侧边聊天

一个软件窗口，两路对话并行。

右侧工作台常驻页，内嵌第二对话窗口实例（复用主程序 `OpenAIChatToolWindow` 复制模式）：
- **真并行生成**：独立 backend + 会话管理，主对话流式回复时，侧边聊天可同时发消息同时生成，互不排队
- **上下文继承**：创建时复制当前活跃窗口的项目上下文与模型选择，新空白会话起步
- **单实例**：插件始终只维护这一个对话实例；工作台切走只隐藏，会话状态全部保留

## 使用

| 入口 | 说明 |
|------|------|
| 右侧工作台「侧边聊天」tab | 点击切到该页 |
| `/twin-chat` | 切换到侧边聊天工作台页 |

## 形态

- 主形态：`register_workbench_tab`（page_id=`twin-chat`）→ 右侧工作台常驻 tab
- 旧宿主无工作台扩展点时降级：`register_floating_card(container="right", default_visible=True)` 常驻右侧浮动卡

工作台页在首次显示时懒创建第二对话窗口；若当时还没有活跃对话窗口，页面显示占位提示，
之后切回本页会重新尝试创建。

## 原理

```
主对话窗口 (tab)  ──► backend A ──► 会话 A ─┐
                                             ├── 并行流式生成，互不阻塞
twin-chat 工作台页 ──► backend B ──► 会话 B ─┘
     └─ OpenAIChatToolWindow(homepage, source_window=当前窗口)
        （复刻 _duplicate_window branch=False 链路，嵌入工作台页容器）
```

复用主程序全部对话能力（消息渲染 / 工具调用 / 模型切换），主程序零改动。

## 依赖

- DriFox >= 0.4.15（工作台页扩展点不可用时自动降级右侧浮动卡）
- 组件：UI（工作台页 / 浮动卡片）
