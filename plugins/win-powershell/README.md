# win-powershell

专用 Windows PowerShell 执行工具（DriFox 工具插件）。

启动前区分工作目录不存在、解释器缺失和执行权限错误。超时后会保留终止前最后 1500 个字符，便于判断卡在哪一步。

## 它解决什么

DriFox 内置的 `bash` 工具在 Windows 下底层也调 PowerShell，但它执行的是**通用 shell 字符串**（cmd / PowerShell 混用、含安全分类与 findstr 修复）。

本插件提供一个**真正的 PowerShell 专用入口**，强制走 PowerShell 原生调用，面向 PS 原生用法：

- cmdlet（`Get-Process`、`Get-ChildItem` …）
- 管道对象（`Get-Process | Where-Object { $_.CPU -gt 10 }`）
- 结构化输出（`... | ConvertTo-Json`、`ConvertTo-Xml`）
- 脚本块（`{ ... }`）

## 编码方案（关键）

- 用 `-EncodedCommand`（UTF-16LE base64）传脚本，彻底规避 Windows 命令行非 ASCII 字符被破坏的问题（直接 `-Command "中文"` 会乱码）。
- 脚本开头三层 UTF-8：`$OutputEncoding`（影响 PS 重定向输出，对 PIPE 场景最关键）+ `[Console]::OutputEncoding`（.NET Console 层）+ `[Console]::InputEncoding`，覆盖 PS 5.1 / PS 7 的编码差异。
- 解码端 BOM 嗅探（UTF-8/UTF-16 LE/BE）→ 严格 UTF-8 → GBK 兜底（兼容外部 exe）→ UTF-8 `errors='replace'` 终极降级（不用 latin-1，避免 0x80+ 字节产生怪字符）。
- stdout/stderr **先合并字节流再统一解码**，避免 PS 5.1 下两者编码错位（stderr 走 OEM/GBK、stdout 走 UTF-8 时分别解码再拼接会出现"半乱码"）。
- 解释器自动检测：优先 `pwsh`（PowerShell 7，UTF-8 更好），回退 `powershell`（Windows PowerShell 5.1，系统自带）。

## 工具：`powershell`

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `command` | string | 是 | 要执行的 PowerShell 脚本/命令/脚本块 |
| `timeout` | integer | 否 | 超时秒数，默认 120（范围 1-3600）。超时后 PowerShell 及其子进程树会被一并强杀 |
| `description` | string | 是 | 一句话自然语言描述这条命令在做什么 |

`danger = dangerous`：可执行任意命令，首次调用会触发权限确认。

**超时行为**：到点后 `taskkill /T /F` 连带杀掉整棵进程树，孙进程（`npm run dev`、`python -m http.server` 等）不会变孤儿继续占端口。自行 detached、连 `taskkill /T` 也够不着的孙进程仍可能残留，但工具不会等它，返回耗时以 `timeout` 为准（上限约 `timeout + 2s`）。

## `description`：折叠卡上显示什么

消息列表里的工具卡折叠时只显示一行预览。没有 `description` 时只能退化为命令首行
（`PowerShell: Get-ChildItem -Path D:\work\...`），扫一眼看不出意图；填了之后直接显示
意图文本，原始命令仍保留在展开后的输出区和权限确认弹窗里。

- 写**意图**，不要复述命令：`遍历插件市场目录结构` ✅ / `执行 Get-ChildItem` ❌
- 缺失时自动回退命令首行，不会报错（schema 标必填，但主程序不做强校验）。

## 示例

```powershell
# 取进程并按 CPU 排序，输出 JSON
Get-Process | Sort-Object CPU -Descending | Select-Object -First 5 | ConvertTo-Json
```

调用参数：`command` 为上面这段脚本，`description` 填 `查看占用 CPU 最高的 5 个进程`。

```powershell
# 读取并解析 JSON 文件
(Get-Content ./config.json -Raw) | ConvertFrom-Json
```

```powershell
# 运行 .ps1 文件
& ".\scripts\deploy.ps1" -Env prod
```

## 安装

1. 把本插件目录放入 `~/.drifox/plugins/win-powershell/`（或 DriFox 工作树 `plugins/`）。
2. DriFox 会自动热加载（1-3 秒），无需重启。
3. 在 `/plugin-marketplace` 中确认已启用。

## 与 bash 工具怎么选

- 需要 **PowerShell 原生能力**（cmdlet、对象管道、结构化输出）→ 用本工具。
- 跑通用 shell 命令 / Git / npm 等 → 用内置 `bash` 即可。
