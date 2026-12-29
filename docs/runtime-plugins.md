# 运行环境类插件

运行环境类插件（runtime plugin）指**不提供业务功能、只把某个可执行运行时注入宿主进程**的插件。
典型场景：宿主打包后 `sys.executable` 指向 `DriFox.exe` 而非 `python.exe`，或用户机器上
根本没装 git，导致依赖这些工具的宿主功能整体不可用。

现有两个参考实现：

| 插件 | 注入内容 | Windows 来源 | Unix 来源 |
| --- | --- | --- | --- |
| `git-runtime` | `git` 及动态库闭包 | 裁剪 MinGit 2.56 | 从 CI runner 自带 git 拷出 + ldd/otool 收集依赖 |
| `python-runtime` | CPython 3.14（stripped）+ uv | python-build-standalone | 同上（PBS 的 bin/ 结构原样保留） |

## 结构

```
plugins/<name>/
├── .drifox-plugin/plugin.json    # deps.prepare 声明 + components.tools=true
├── opsprep/<script>.py           # 构建期准备脚本（CI 执行，不入包）
├── tools/<name>.py               # 运行期 register()，只做 PATH 注入
└── deps/<platform>/              # 准备脚本产物，gitignore，不入库
```

## 构建期：deps.prepare

在 manifest 里声明每个平台的准备脚本：

```json
"deps": {
  "prepare": {
    "win32":  { "script": "opsprep/win_minigit.py" },
    "linux":  { "script": "opsprep/unix_system.py" },
    "darwin": { "script": "opsprep/unix_system.py" }
  }
}
```

`tools/prepare_deps.py` 会以固定协议调用：

```
python <plugin>/<script> --platform <plat> --dest <plugin>/deps/<plat> [--check]
```

实现要点：

- `--dest` 是唯一输出位置，不要往别处写文件
- `--check` 命中即 `return 0`，避免每次 CI 重下几百 MB
- 失败要非 0 退出并打印**可定位**的原始错误，不要吞掉
- 三平台都要有实现，缺平台等于该插件不出包

### Windows 脚本三个坑

1. **stdout 是 cp1252。** 入口必须做编码兜底，否则第一处中文 `print` 抛
   `UnicodeEncodeError`，而 Traceback 指向的是那行 print，看起来像逻辑错误：

   ```python
   for _stream in ("stdout", "stderr"):
       _s = getattr(sys, _stream, None)
       if _s is not None and hasattr(_s, "reconfigure"):
           try:
               _s.reconfigure(encoding="utf-8", errors="replace")
           except (ValueError, OSError):
               pass
   ```

2. **workflow 的 shell 是 PowerShell。** 不能在 workflow 里写 bash 反斜杠续行；
   命令一律写成单行，跨平台 steps 才能共用。

3. **API Set 虚拟名。** `api-ms-win-*.dll` / `ext-ms-win-*.dll` 只是转发声明，
   磁盘上没有实体文件。做 DLL 闭包时按系统库跳过，否则会误报缺依赖。

## 运行期：register() 注入 PATH

`tools/<name>.py` 只有一个副作用：把 `deps/<platform>/` 写进 `os.environ["PATH"]`。
宿主启动任何子进程（bash 工具、MCP launcher、插件脚本）都会继承，无需改宿主代码。

三条硬约定：

### 1. 系统已有就不覆盖

注入前先探测系统是否已有可用版本（检查 PATH，且**排除本插件目录**，否则热重载第二次
会把自己刚注入的当成系统自带）。已有则跳过，避免把用户手动升级的版本顶掉。

### 2. 前置与追加分两档

只有当系统**完全没有**该运行时时才前置（让包内版本优先）。若系统已有主程序、只缺配套
工具（如已有 python 但没有 uv），必须**追加到末尾**，否则包目录里同名的 `python.exe`
会顶掉用户环境——这与「不覆盖」的承诺直接冲突。

```python
def inject_path(prepend: bool = True) -> bool:
    ...
```

### 3. 幂等

`register()` 会被 watcher 在热重载时重复调用。判据用「目标目录已在 PATH 的对应位置」，
命中即返回，不做重复插入。

## 发布

deps 二进制**绝不入库**（已被反复强调）。仓库只留源码，二进制由 CI 三平台矩阵构建：

```
detect → build(win32/linux/darwin 各自 prepare_deps + 打包) → publish(合并三平台产物)
```

本地构建时，只有包含可入包文件的 `deps/` 才会被采用。空目录或仅含缓存的目录会继续查找 `--deps-backup` 提供的依赖。

`tools/build_plugin_tarballs.py --deps-source pip --strict-deps` 负责打包；
它的 `--deps-source pip` 只影响 `dependencies.pip` 通道，不影响 `deps.prepare` 产物，
两条通道互不干扰。

## 常见故障定位

| 现象 | 查什么 |
| --- | --- |
| 插件 reloaded 但命令仍走系统版本 | 日志里应有「系统已有 X，跳过注入」，这是预期行为 |
| 日志无任何插件输出 | `tools=True` 是否在 reloaded 行里；manifest 是否声明 `components.tools` |
| CI 构建步骤 exit 1 但无中文报错 | windows runner 的 cp1252 编码坑，见上 |
| 包内二进制在开发机跑不起来 | 缺动态库。Windows 靠 exe 同目录 DLL，Unix 需 `LD_LIBRARY_PATH`/`DYLD_LIBRARY_PATH` + `GIT_EXEC_PATH` |

验证命令：

```
findstr /c:"[git-runtime]" /c:"[python-runtime]" "%USERPROFILE%\.drifox\logs\all.log"
```

