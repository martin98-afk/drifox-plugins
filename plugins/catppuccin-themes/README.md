# catppuccin-themes

Catppuccin 四套主题，翻译自[官方色板](https://github.com/catppuccin/palette)，映射 DriFox 全部 102 个颜色 token。

## 主题

| id | 名称 | 明暗 |
|---|---|---|
| `catppuccin-latte` | 卡布奇诺·拿铁 | 浅色 |
| `catppuccin-frappe` | 卡布奇诺·法布奇诺 | 深色 |
| `catppuccin-macchiato` | 卡布奇诺·玛奇朵 | 深色 |
| `catppuccin-mocha` | 卡布奇诺·摩卡 | 深色 |

## 切换

```
/theme catppuccin-mocha
```

## 映射说明

Catppuccin 的 26 个语义色按层级映射到 DriFox 的 token：

- `base` / `mantle` / `crust` → 内容区与窗口渐变底
- `surface0-2` → 卡片背景、边框、分割线
- `text` / `subtext0-1` / `overlay0-2` → 三级文字
- `mauve` → 主色调（accent / 选中态 / 发送按钮）
- `peach` → 互补暖色（assistant 卡强调、归档态）
- `sky` / `blue` → 用户卡强调、时间线、环形进度
- `green` / `yellow` / `red` → 语义状态色（成功/警告/错误）

保留四套原色板的背景和主文字。根据实际叠色调整次文字、强调色与按钮渐变，拿铁的浅底搭配深色工具标题。

## 与上游的差异

- 使用 `backgrounds:` 新 schema（`window` / `sidebar` / `scene` 三区域），不用已废弃的 `background.chat_list`。
- 未配置壁纸图片，只设纯色底。要加壁纸把图片放进主题目录，在 `backgrounds.scene.image` 写文件名。
- `input_glow_preset: breath`（DriFox 内置四档发光预设之一）。

## 阅读与操作

在「设置 → 外观 → 主题」按名称选择。表中列出当前配色和输入框聚焦样式。

| 主题 | 标识 | 强调色 | 输入框聚焦 |
| --- | --- | --- | --- |
| 卡布奇诺·法布奇诺 | `catppuccin-frappe` | `#d1abe9` | 呼吸光 |
| 卡布奇诺·拿铁 | `catppuccin-latte` | `#6c12e2` | 呼吸光 |
| 卡布奇诺·玛奇朵 | `catppuccin-macchiato` | `#c6a0f6` | 呼吸光 |
| 卡布奇诺·摩卡 | `catppuccin-mocha` | `#cba6f7` | 呼吸光 |

四套配色分别校准用户与助手文字，浅色和深色切换时工具标题也跟随调整。输入提示和聚焦边框更清晰，侧栏悬停、选中与滚动条拖动区域采用不同的明暗层次。
