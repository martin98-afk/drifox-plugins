# crema-leaves 插件 — DriFox 官方插件

**奶油树影** — 奶油黄浅色与暖褐深色两套主题，共享同一树影静态背景素材，叶隙光影覆盖对话区（复刻 HanaAgent LeavesOverlay 视觉效果）。

## 功能

| 特性 | 说明 |
|------|------|
| 🌞 **浅色主题** | `crema-leaves-light` — 奶油黄底，金棕色（`#7f5d08`）用于文字与操作 |
| 🌙 **深色主题** | `crema-leaves-dark` — 暖褐暗底，亮金点缀（`#d9a12b`），`mode: dark` |
| 🃏 **共享素材** | 两套主题引用同一静态 PNG `themes/leaves-overlay.png`（约 56KB），安装体积只算一份 |
| 🖼 **背景层** | yaml `backgrounds.chat.image` 驱动；浅色 opacity 0.20 / 深色 0.24 |
| 🎨 **全量 token** | 覆盖基础色/卡片/语法高亮/标签/用户-AI 卡片/输入框/时间线/上下文圆环等全部语义色 |

> 树影遮罩为 RGB 全黑 + alpha 遮罩，普通 alpha 混合即压暗。深色主题下是「暗上加暗」，对比天然弱于浅色，属机制特性。
>
> **历史**：素材原为 72 帧动画 WebP，实测逐帧完全相同（静态图被包成动画，白占 2.66MB），已改为首帧静态 PNG，体积降 98%。

## 安装

插件位于 `plugins/crema-leaves/`，DriFox 启动时自动发现。

```bash
# Windows
xcopy plugins\crema-leaves %USERPROFILE%\.drifox\plugins\crema-leaves /E /I /Y

# Linux / macOS
cp -r plugins/crema-leaves ~/.drifox/plugins/
```

启动 DriFox 后切换主题：

```bash
/theme crema-leaves-light
# 或
/theme crema-leaves-dark
```

## 目录结构

```
plugins/crema-leaves/
├── .drifox-plugin/
│   └── plugin.json              # manifest（components.themes=true）
├── __init__.py                  # Python 包标记
├── themes/
│   ├── leaves-overlay.png       # 共享树影静态图（两套主题经 ../leaves-overlay.png 引用）
│   ├── crema-leaves-light/
│   │   └── crema-leaves-light.yaml
│   └── crema-leaves-dark/
│       └── crema-leaves-dark.yaml
├── icon.png / icon_dark.png     # 插件图标
└── README.md                    # 本文件
```

## 素材出处

`leaves-overlay.png` 首帧来自 [HanaAgent](https://github.com/liliMozi/openhanako)（liliMozi/openhanako）的 LeavesOverlay 素材，Apache-2.0 许可。

同目录的 `leaves-overlay.mp4` 是原始素材（两套 yaml 已不再引用），仅作再生成 PNG 的源保留。

## 参考

- 主题规范：[`docs/themes.md`](../../docs/themes.md)
- 插件 manifest 规范：[`docs/plugin-manifest.md`](../../docs/plugin-manifest.md)

## 阅读与操作

在「设置 → 外观 → 主题」按名称选择。表中列出当前配色和输入框聚焦样式。

| 主题 | 标识 | 强调色 | 输入框聚焦 |
| --- | --- | --- | --- |
| 奶油树影·深 | `crema-leaves-dark` | `#d9a12b` | 聚焦光 |
| 奶油树影·浅 | `crema-leaves-light` | `#7f5d08` | 柔光 |

正文和工具标题按实际叠色调整，减少背景对阅读的干扰。输入提示和聚焦边框更清晰，侧栏悬停、选中与滚动条拖动区域采用不同的明暗层次。
