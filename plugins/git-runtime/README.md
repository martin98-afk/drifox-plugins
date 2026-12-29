# git-runtime

给没有安装 Git 的机器提供随包的 Git 运行时，安装即用，无需重启宿主。

在 macOS 和 Linux 上，随包 Git 会先在独立环境里带上动态库和辅助程序目录完成自检。只有通过后才更新当前进程，热重载也会去除本插件重复的动态库路径。

## 为什么

DriFox 的工作树管理、回合改动、项目自动 git init 都依赖系统 git。没装 git 的
机器上这些功能整体不可用，而用户往往不知道该装什么、装哪个版本。

插件把一份裁剪过的 Git 运行时随安装包分发，加载时前置到进程 `PATH`，宿主
随后启动的所有 git 子进程都能命中。

## 系统已有 git 时不覆盖

`ensure_git()` 的优先级：

1. **系统已有 git** → 完全不动 PATH（不覆盖用户自己装的更新版本）
2. 系统没有、随包 git 完整 → 注入 PATH 并清宿主缓存
3. 都没有 → 返回 False，宿主按「无 git」降级

macOS / Linux 通常预装 git（Xcode CLT / 包管理器），此插件在那两类机器上
多数情况直接走第 1 条、什么都不做。打包三平台是为了覆盖「干净容器」与
「未装 CLT 的 macOS」。

## 纯后台，无界面

`components` 只声明 `tools`，不注册任何 UI 插槽、命令、浮动卡。

注入时机是 `tools/*.py` 的 `register()`——由主程序在 ToolRegistry 首次被
消费时惰性调用。那是启动路径上必然发生的事件（构建 system prompt 就要读
工具 schema），比 SessionStart hook 更早，不依赖用户开会话。

插件在界面上没有入口，装了也看不见。要确认是否生效，看日志里的
`[git-runtime]` 行。

## 目录

```
git-runtime/
  .drifox-plugin/plugin.json    # manifest（platforms 三平台，components: tools）
  tools/git_runtime.py          # 注入与探测逻辑（register 入口）
  deps/win32/                   # Windows 二进制，CI 生成，不入库
  deps/linux/                   # Linux 二进制，CI 生成，不入库
  deps/darwin/                  # macOS 二进制，CI 生成，不入库
```

`deps/` 被 `.gitignore` 的 `plugins/*/deps/` 规则忽略，由 CI 在打包前生成。

## 三平台二进制来源

CI 在三个 runner 上分别准备（`tools/fetch_git_runtime.py`）：

| 平台 | runner | 来源 | 处理 |
|---|---|---|---|
| Windows | `windows-latest` | git-for-windows 的 MinGit zip | PE 导入表解析依赖闭包，裁剪 |
| Linux | `ubuntu-latest` | runner 自带 git | 拷 git + `libexec/git-core` + `ldd` 解析 .so |
| macOS | `macos-latest` | runner 自带 git（Xcode CLT） | 拷 git + `libexec/git-core` + `otool -L` 解析 dylib |

必须在对应平台 runner 上准备：三种二进制格式互不通用，且裁剪后的自检要
真跑一次 `git --version` 和 `git ls-remote`，只有同平台 runner 能做。

### 体积

| 平台 | 解压后 | tarball |
|---|---|---|
| Windows | 19.5 MB | 9.13 MB |
| Linux / macOS | 与 runner 自带 git 相关，约 10~30 MB | 待实测 |

### Windows 裁剪保留 18 个文件

`git.exe`、`git-remote-https.exe`、curl/TLS 后端、压缩与 IDN 依赖。删掉的是
服务端工具（git-daemon/http-backend）、`scalar`、`git-lfs`、tcl/tk、perl
脚本、文档与翻译。

### 一个必踩的坑

`git-remote-https.exe` **运行时用 `LoadLibraryExW` 动态加载** `libcurl-4.dll`，
这层依赖不在 PE 导入表里。只做静态闭包解析会得到 7 个文件，看着能跑
`git --version`，但一执行 push/pull 就报
`failed to load library 'libcurl-4.dll'`。

`fetch_git_runtime.py` 用两条独立防线兜住：

1. `REMOTE_RUNTIME_DLLS` 显式列出运行时加载项（curl 家族 / IDN / SSH / HTTP2）
2. `REMOTE_TLS_BACKENDS` 二选一校验 TLS 后端（`libcurl-4.dll` 原生 SChannel
   版，或 `libcurl-openssl-4.dll` + `libssl` + `libcrypto` 组）

自检还会真跑一次 `git ls-remote`：网络不通不算失败（CI 出网策略各异），但
出现 `failed to load library` 一律判定裁剪不完整。

## 宿主侧配合

注入成功后插件会清一次宿主的 git 探测缓存（`app.utils.git_worktree`）：

```python
D._git_available = None
for cache in (D._detect_cache, D._info_cache, D._branch_cache,
              D._worktrees_cache, D._is_worktree_cache):
    cache.clear()
```

原因：宿主启动时若判定「没装 git」，`_git_available` 会缓存 False，各结果
缓存里也会留下「这个目录不是仓库」的负结果。只改 PATH 不清缓存，已探测过
的目录仍会显示不可用。

## 卸载

删插件目录即可。`PATH` 是本进程内的 `os.environ` 修改，进程退出即失效，
不写系统环境变量，不需要额外清理。

## 已知限制

- **不支持 SSH 远程**（Windows）：未带 `ssh.exe`。`git@github.com:...` 形式
  会失败，用 HTTPS 或用户自装 git。
- **每次启动都要注入**：`PATH` 是进程级的，不是装一次永久生效。
- **退出码冲突**：插件在 `deps/` 不完整时不报错，只记日志并返回 False，
  不影响宿主其余功能。

## 图标许可

Git Logo by [Jason Long](https://bsky.app/profile/jasonlong.me) is licensed
under the [Creative Commons Attribution 3.0 Unported License](https://creativecommons.org/licenses/by/3.0/).

来源：<https://git-scm.com/community/logos>
