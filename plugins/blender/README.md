# blender

把本机 Blender 接进 DriFox：模型能看视口、跑 `bpy` 代码、读场景、迭代建模。

macOS 可以直接传入 `Blender.app` 路径，也会搜索系统和用户的应用程序目录。诊断按平台定位用户插件，指定路径错误时不会切换到另一份安装。并发视口截图分别写入独立临时目录。

## 组成

| 部分 | 作用 |
|---|---|
| `addon/blender_mcp_addon.py` | Blender 侧 addon（上游 [ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender)，MIT）。在 Blender 里起本地 TCP 服务，把命令排队回主线程执行 `bpy` |
| `.mcp.json` | `uvx mcp-for-blender` 提供主工具面：`execute_blender_code` / `get_viewport_screenshot` / `get_scene_info` / 资产库等 |
| `tools/blender.py` | 装 addon、三级体检、直连备用通道（`blender_run` / `blender_view`） |
| `skills/blender-modeling/` | 建模方法论：六步、修改器栈、坑表 |

## 安装

1. 装 Blender 4.x（官网 zip 解压即可，不需要装在固定位置）。插件会自动探测 `blender.exe`，也可用 `blender_path` 参数或环境变量 `BLENDER_EXE` 指定。
2. 对模型说「帮我装好 Blender 的 addon」，或直接调工具 `blender_setup`。它跑一次 `blender --background` 完成安装并启用。
3. **打开 Blender（GUI）**。addon 启用时会自动起本地服务（默认 `127.0.0.1:9876`）。
4. 调 `blender_doctor` 确认三级通过：TCP → addon ping → bpy 场景。
5. 首次用 MCP 工具时，`uvx` 会联网拉 `mcp-for-blender`（几十 MB，宿主连接超时 90s，够）。

没有任何 Python/uv 的机器：装 `python-runtime` 插件，它会随包提供 `uvx` 并注入 PATH。

## 用法

```
# 让模型自己来
"在 Blender 里做个 1.2 米高的方块机器人，然后截图给我看"

# 手动验证
blender_doctor
blender_run(code="import bpy; print(len(bpy.data.objects))")
blender_view(max_size=1200)
```

`blender_run` / `blender_view` 是**备用通道**：MCP 的 `execute_blender_code` / `get_viewport_screenshot` 不可用（离线、uvx 装不上）时用，产物同样进卡片。

## 为什么需要 addon，不能直连 Blender

`bpy` 的所有操作只能在 Blender 主线程执行，外部进程直接调会崩或静默失效。addon 起一个本地 TCP 服务，把外部命令丢进 `command_queue`，由 `bpy.app.timers` 在主线程 drain。`blender -b`（无头）下 addon 拒绝起服务，所以必须对着一个开着的 GUI Blender。

协议：命令 `{"type": "...", "params": {...}}`，应答 `{"status", "result" | "message"}`；应答**无帧分隔符**，客户端读到能 `json.loads` 才算一帧结束。

## 安全

addon 的 socket **没有鉴权**，能连上 9876 的本机进程就能在 Blender 里执行任意 Python。默认只绑 `127.0.0.1`，别改成 `0.0.0.0`，也别把它转发到公网。

`blender_run` 与 MCP 的代码执行工具都是 `dangerous` 级别，每次调用走授权确认。

## 许可

本插件自有代码 MIT。`addon/blender_mcp_addon.py` 来自 [ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender)（MIT，见 `addon/NOTICE.md`）。MCP 服务端是 PyPI 包 `mcp-for-blender`，由 `uvx` 现场拉取，不随本插件分发。
