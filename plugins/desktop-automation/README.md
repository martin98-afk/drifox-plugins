# desktop-automation — 电脑控制

用一个工具 `computer` 操作桌面应用：读界面元素、点击、输入、按键、滚动、启停应用、校验状态。
Windows / macOS / Linux 同一套语义，内核是 [Cua Driver](https://github.com/trycua/cua)（Rust，MIT）。

## 为什么换内核

v1.x 是四件套（`ui_tree` / `screenshot` / `mouse` / `keyboard`），自己用 PowerShell + .NET
UIAutomationClient 读 Windows 无障碍树，用 pynput/mss 做坐标控制。问题有三：

1. **只有 Windows 有元素树**。mac/Linux 上 `ui_tree` 直接返回「仅支持 Windows」，等于只剩盲点坐标。
2. **三步往返 + 坐标链路会漂移**。每次动作都要「先读树 → 按名字反查 → 换算 DPI 坐标」，
   界面一重绘序号就失效，多屏缩放场景换算易错。
3. **点完不知道点中没有**。没有快照版本管理、没有批量执行、没有结果校验。

Cua Driver 把这些都做完了：`element_token` 是快照内稳定句柄，`run_steps` 一次发完已知动作
并回传变化，`verify_state` 做结构化断言，三平台统一（Windows UIA / macOS AX / Linux AT-SPI）。

## 工具

只有 `computer` 一个。

| action | 作用 |
| --- | --- |
| `list_windows` | 列出可操作窗口（可传 `app` 直接选定目标） |
| `get_state` | 读元素树 + 截图；`query` 定向过滤，`since="latest"` 只拿增量 |
| `click` / `double_click` / `right_click` | 按 `element_token` 或坐标点击 |
| `type_text` / `press_key` / `hotkey` | 输入文本、按键、组合键 |
| `set_value` | 直接写值（ValuePattern，不模拟键盘） |
| `scroll` / `drag` | 滚动、拖拽 |
| `launch_app` / `kill_app` | 启动应用（自动绑定新窗口）/ 结束进程 |
| `bring_to_front` / `set_window_frame` | 前置窗口 / 调整位置尺寸 |
| `verify` | 结构化校验（检查点用） |

也可用 `steps` 参数一次发多个动作，驱动在首个失败处停下并回传变化。

## 典型用法

```
computer(action="launch_app", app="notepad.exe")
computer(action="get_state", query="文本编辑器")          # 定向读，约 2K 字符
computer(action="type_text", text="你好")                 # 后台投递，不抢焦点
computer(steps=[
  {"tool": "click",      "args": {"element_token": "0"}},
  {"tool": "type_text",  "args": {"text": "hello"}},
  {"tool": "press_key",  "args": {"key": "Return"}},
])
computer(action="verify", expect={"window_title_contains": "hello"})
```

`element_token` 里的行号 `[N]` 就是 token，本工具会自动补全成 `<snapshot_id>:N`，
所以直接写 `element_token="3"` 即可。

## 投递方式

默认 `background`：走 UIA Invoke / PostMessage，**不切换前台、不抢焦点**，可以操作最小化的窗口。

驱动判断某目标不支持后台投递时会返回 `background_unavailable`，本工具**自动**改前台重试一次
（不需要你在参数里预判）。控制台（`ConsoleWindowClass`）、部分 WinUI/Chromium 目标属于这类。

前台投递依赖 Windows 允许切前台；被系统前台锁定拒绝时会返回
`foreground_unavailable`，此时窗口必须可见且能获得焦点。

## 平台支持

| 平台 | 状态 | 说明 |
| --- | --- | --- |
| Windows | 完整 | UIA + SendInput/PostMessage |
| macOS | 完整 | 需授权「辅助功能」与「屏幕录制」 |
| Linux | **仅 X11** | Wayland 会话下驱动不可用，工具会直接返回原因并提示切到 Xorg |

## 打包

驱动二进制按平台随包分发，由 CI 在对应 runner 上准备：

```
opsprep/fetch_cua.py --platform <win32|linux|darwin> --dest deps/<platform>
```

manifest 里用 `deps.prepare` 声明，三平台矩阵各自跑一次。脚本从 GitHub Releases 下载
并校验 sha256（拿不到校验和时默认拒绝安装，可用 `--allow-unverified` 显式放行）。

macOS 用 universal 包（一份覆盖 Intel 与 Apple Silicon）。

## MCP 接入

驱动本身是标准 MCP server。宿主只放行 python/node/uv 等运行时做 stdio launcher，
所以 `.mcp.json` 里声明的命令是 `python`，由 `bridge/cua_stdio_bridge.py` 纯字节转发到驱动。
这样既不改宿主的白名单安全边界，也不用在宿主里为单个插件开洞。

首次连接时宿主会要求确认一次（非内置源），确认后绑定 command+args 指纹。

驱动默认不随宿主启动：`.mcp.json` 里 `enabled` 为 false，避免 cua 的全部工具
常驻占用上下文。`computer` 首次调用会自动临时开启后端（不写配置、不进常驻工具
列表）并重试一次，无需手动执行 `mcp_manage`。

## 权限

`computer` 标记为 `dangerous`，默认需要用户在权限卡片里显式开启。它读到的内容是整屏界面，
与截图同级的敏感性。
