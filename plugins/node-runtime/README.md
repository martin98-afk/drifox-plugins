# node-runtime

给没有安装 Node.js 的机器提供随包的 Node.js、npm 与 npx，安装即用。

已有 Node.js 时先用系统解释器检查缺失的 npm 和 npx，再补充通过自检的工具并刷新启动器。只有 npm 或 npx 已安装时也保留原来的解析顺序。每条自检命令最多等待十秒。

## 为什么需要

宿主不内置 Node.js，但依赖 Node 的功能面很宽：

- **MCP 服务**：宿主 MCP launcher 白名单包含 `node/npx/npm/pnpm/yarn/bun/bunx/deno`，
  市场里 context7、superclaude 系列等 MCP 配置都以 `npx -y some-server` 启动
- **LSP 服务器**：tailwind-pro 等用 `npx` 拉起
- **插件脚本**：video-shotcraft（Remotion）、ppt-deck、docx-paper、hyperframes、
  code-video-showcase 等大量插件需要 `npm install` / `node`
- **skills CLI**：`npx skills` 本身是 npm 包

用户机器没装 Node 时这些功能整体不可用。本插件随包分发官方 Node.js，
加载时注入 PATH。

## 系统已有就不覆盖

`ensure_node()` 的优先级：

1. **系统已有 node** → 不动 PATH（不覆盖 nvm / fnm / 官方安装）
   - 但若系统缺 npm / npx，仍会把随包的对应命令追加到 PATH 末尾
2. 系统没有、随包完整 → 注入 PATH
3. 都没有 → 返回 False

## 纯后台，无界面

`components` 只声明 `tools`。注入时机是 `tools/*.py` 的 `register()`，由
ToolRegistry 首次被消费时惰性调用——启动路径上必然发生，不依赖用户开会话。

## 目录

```
node-runtime/
  .drifox-plugin/plugin.json
  tools/node_runtime.py       # 探测 + 注入
  opsprep/fetch_node.py       # 三平台拉取与裁剪（CI 用）
  deps/<platform>/            # 二进制，CI 生成，不入库
```

## 三平台二进制来源

| 平台 | 官方包 | 处理 |
|---|---|---|
| Windows | `node-v<ver>-win-x64.zip` | 删 CHANGELOG/README/bat，保留 node.exe + npm.cmd + npx.cmd + node_modules/npm |
| Linux | `node-v<ver>-linux-x64.tar.xz` | 删 include/share，strip node |
| macOS | `node-v<ver>-darwin-arm64.tar.gz` | 删 include/share，strip node + ad-hoc 重签名 |

版本取官方 `index.json` 里的**最新 LTS**（当前 v26.x）。

### 为什么保留官方目录结构

Windows 的 `npm.cmd` / `npx.cmd` 用 `%~dp0` 找同级的 `node.exe` 与
`node_modules/npm/bin/*-cli.js`；Unix 的 `bin/npm` 是指向
`../lib/node_modules/npm/bin/npm-cli.js` 的符号链接。任何拍平都会让
npm/npx 找不到自己，所以整棵目录原样保留，只删无用文件。

Unix 的符号链接在 tar 解压时被跳过，由准备脚本重建为 sh 转发脚本：

```sh
#!/bin/sh
here="$(cd "$(dirname "$0")" && pwd)"
exec "$here/node" "$here/../lib/node_modules/npm/bin/npm-cli.js" "$@"
```

### macOS strip 必须重签名

`strip` 会破坏 Mach-O 的代码签名，未重签的二进制被 Gatekeeper 直接
SIGKILL（`Killed: 9`）。准备脚本 strip 后执行
`codesign --force -s - bin/node`，并真跑一次 `node --version` 验证；
失败则回滚未裁剪版本。

## 体积

| 平台 | 官方包 | 裁剪后 |
|---|---|---|
| Windows x64 | 41 MB (zip) | 预估 ~30 MB |
| macOS arm64 | 58 MB (tar.gz) | 预估 ~50 MB（strip 后） |
| Linux x64 | 34 MB (tar.xz) | 预估 ~30 MB（strip 后） |

Windows 的 `node.exe` 约 100 MB 不能 strip（PE 无对应工具），是压缩后
体积的主要来源。

## 自检

`fetch_node.py --check` 做三件事：

1. `node` / `npm` / `npx` 与 `node_modules/npm/bin/*-cli.js` 文件存在
2. `node --version` 能跑
3. `npm --version`、`npx --version` 能跑（Windows 经 `cmd /c`，`.cmd`
   不能直接 CreateProcess）

## 已知限制

- **Windows 上 `.cmd` 的启动链路**：宿主 MCP 用 mcp SDK 的
  `get_windows_executable_command` 把 `npx` 解析成 `npx.cmd` 全路径，再经
  `anyio.open_process` 直接 CreateProcess。CPython 的 `subprocess` 只在
  `shell=True` 时包 `cmd /c`，直接 exec `.cmd` 会失败。插件侧保证命令在
  PATH 里，这条链路的修复属于宿主 `mcp_tools` 的范围。
- **npm 缓存不跟插件走**：`npx` 首次拉包缓存在 `~/.npm/_npx`，
  `npm i -g` 装到用户全局 prefix。卸载插件不会清这些缓存，属于 npm
  自身的目录约定。

## 图标许可

Node.js Logo © OpenJS Foundation，按
[Node.js 商标政策](https://nodejs.org/en/about/trademark) 使用。图形路径
取自 simple-icons 的 Node.js 单色版本（CC0），按官方品牌绿
（`#5FA04E` / `#6CC24A`）填充。

本插件与 OpenJS Foundation 无隶属关系，未被其背书。
