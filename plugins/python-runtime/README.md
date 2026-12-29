# python-runtime

给没有安装 Python 的机器提供随包的解释器、uv 与 uvx，安装即用。

macOS 和 Linux 自动识别 `bin/python3` 与旧版根目录下的解释器。热重载会排除这两处再查系统环境，补上缺失的 uv 或 uvx 后会通知启动器重新探测。

## 为什么需要

宿主是 PyInstaller 打包的 CPython，运行期：

```python
sys.executable  # → DriFox.exe，不是 python.exe
sys.frozen      # → True
```

所以用户机器上没装 Python 时，任何「用 Python 跑个脚本」的需求都会失败：

- MCP 服务配置成 `uvx some-server` 或 `python xxx.py`
- 插件的 `python -m xxx` 调用
- LSP 服务器（pyright 等）的 Python 依赖

本插件随包分发 standalone CPython 与 uv，加载时注入 PATH。

## 边界：只当外部工具用

**这个 Python 不能 import 宿主模块。** 宿主是 CPython 3.14 + PyQt5 的 frozen
环境，随包解释器只负责：

- 作为子进程运行独立脚本（MCP server、用户脚本）
- 提供 `uv` / `pip` 装第三方包的环境

注意 `uvx` 是 uv 发布包里的**独立二进制**，不是 uv 的子命令别名。宿主
MCP launcher 白名单里有 `uvx`，大量 MCP 配置以 `uvx some-server` 启动，
所以插件同时落地 `uv` 与 `uvx` 两个可执行文件。

交叉 import 宿主模块会因 ABI/版本差异失败。这是设计约束，不是缺陷。

## 系统已有就不覆盖

`ensure_python()` 的优先级：

1. **系统已有 Python** → 不动 PATH（不覆盖 conda / pyenv / 官方安装）
   - 但若系统只有 Python 缺 uv / uvx，仍会把随包的对应二进制追加到
     PATH 末尾（MCP 的 `uvx` 需要）
2. 系统没有、随包完整 → 注入 PATH
3. 都没有 → 返回 False

## 纯后台，无界面

`components` 只声明 `tools`。注入时机是 `tools/*.py` 的 `register()`，由
ToolRegistry 首次被消费时惰性调用——启动路径上必然发生，不依赖用户开会话。

## 目录

```
python-runtime/
  .drifox-plugin/plugin.json
  tools/python_runtime.py       # 探测 + 注入
  opsprep/fetch_python.py       # 三平台拉取（CI 用）
  deps/<platform>/              # 二进制，CI 生成，不入库
```

## 三平台二进制来源

| 平台 | 来源 | 处理 |
|---|---|---|
| Windows | python-build-standalone + uv zip | 剥顶层拍平到 `deps/win32/` |
| Linux | 同上（`.tar.gz`） | 保留 `bin/`+`lib/` 结构 |
| macOS | 同上（`.tar.gz`） | 保留 `bin/`+`lib/` 结构 |

- **CPython**：`astral-sh/python-build-standalone`，固定 `3.14`（与宿主
  `PIP_PY_VERSION` 对齐），取 `install_only_stripped`（去调试符号，功能一致）
- **uv**：`astral-sh/uv`，取 latest（独立工具，无需与宿主对齐）

### 为什么 Unix 下要保留 bin/ 结构

python-build-standalone 的 Unix 布局是 `python/bin/python3` + `python/lib/python3.14/`。
解释器按**可执行文件的相对路径**推导 `sys.prefix`，把 `python3` 从 `bin/`
挪到根目录会找不到标准库。

所以插件注入 PATH 时加两个目录：

```
deps/<plat>/bin/   ← 提供 python3
deps/<plat>/        ← 提供 uv / uvx
```

Windows 无此问题（全拍平在根）。

## 体积

| 项 | 压缩包 |
|---|---|
| CPython 3.14 stripped（Windows x64） | 22.6 MB |
| uv（Windows x64） | 14.9 MB |
| uvx（Windows x64） | 0.3 MB |
| 合计（tarball 内） | 待 CI 实测，预估 30~35 MB |

### 为什么不用 `uv python install` 自举

那会在用户机器上下载解释器（需联网一次），与本插件「安装即用」的目标冲突。
解释器预打包，uv 只作包管理器与工具运行器。

## 自检

`fetch_python.py --check` 做五件事：

1. 解释器、uv 与 uvx 文件存在
2. `python --version` 能跑
3. `uv --version` 能跑
4. `uvx --version` 能跑
5. **实际 import 标准库**（`json`/`ssl`/`sqlite3`/`urllib.request`）——
   防「解释器能启动但 stdlib 缺文件」

第 4 项是必要的：tar 解压跳过了符号链接与部分目录时，`--version` 仍会通过。

## 图标许可

Python Logo © Python Software Foundation，按
[PSF 商标政策](https://www.python.org/community/logos/) 使用（仅图形、
不含 wordmark）。图形路径取自 simple-icons 的 Python 单色版本，按官方
蓝黄配色（`#3776AB` / `#FFD43B`）拆成两条 path。

本插件与 PSF 无隶属关系，未被其背书。
