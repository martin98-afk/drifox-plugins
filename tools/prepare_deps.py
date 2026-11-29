#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""prepare_deps.py — 插件运行环境二进制准备调度器（CI / 本地通用）。

## 解决的问题

有些插件要在用户机器上提供外部运行时（git / python / node / ripgrep…）。
这些二进制不能进仓库（体积 + 三平台互不通用），只能构建时按平台拉取。
拉取逻辑本身平台间差异极大（Windows 是 PE+DLL 闭包，Linux 是 ELF+so，
macOS 是 Mach-O+dylib），不可能写成一个万能脚本。

本调度器只做三件真正共性的事：

1. **按 manifest 决定做不做**：插件在 ``.drifox-plugin/plugin.json`` 里声明
   ``deps.prepare.<platform>``，没声明就跳过（普通插件零影响）。
2. **约定调用协议**：以子进程方式跑插件自带的准备脚本，传入目标目录。
3. **统一校验与失败语义**：准备完跑一次 ``--check``；失败不中断其它插件，
   最后汇总返回码（CI 里表现为「这个插件的包不发布，其余照发」）。

平台特有的逻辑留在各插件的 ``opsprep/`` 下，谁的问题谁维护，调度器不膨胀。

## manifest 声明格式

```json
{
  "deps": {
    "prepare": {
      "win32":  {"script": "opsprep/win_minigit.py", "args": ["--version", "2.56.1"]},
      "linux":  {"script": "opsprep/unix_system.py"},
      "darwin": {"script": "opsprep/unix_system.py"}
    }
  }
}
```

- ``script``：相对插件根的准备脚本路径
- ``args``：可选，追加给脚本的参数数组（字符串列表，不经过 shell）

## 准备脚本协议（插件侧必须遵守）

    python <script> --platform <platform> --dest <deps_dir> [额外的 manifest args...]
    python <script> --platform <platform> --dest <deps_dir> --check

- ``--dest``：产物目录，即 ``<plugin>/deps/<platform>/``
- ``--check``：只校验，不下载/写入
- 退出码 0 = 成功，非 0 = 失败（stderr 说明原因）

``--check`` 是硬要求：CI 用它做构建前置门禁，缺了它「装上了跑不起来」
的包会静默发出去（git-runtime 的 libcurl 漏包事故就是这类）。

## 用法

    # CI：准备本次要发布的全部插件
    python tools/prepare_deps.py --plugins "git-runtime,python-runtime" --platform win32

    # 本地：只准备某一个插件
    python tools/prepare_deps.py --plugins python-runtime --platform linux

    # 只校验（不写盘）
    python tools/prepare_deps.py --plugins all --platform win32 --check
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGINS_DIR = REPO_ROOT / "plugins"
MANIFEST_REL = Path(".drifox-plugin") / "plugin.json"

# ── 强制 UTF-8 输出（必须在任何 print 之前）─────────────────────────
# GitHub Actions 的 windows-latest runner 上 sys.stdout.encoding 是 cp1252，
# 打印中文直接抛 UnicodeEncodeError 让 job 失败；linux/darwin 默认 UTF-8，
# 所以同一份矩阵里只有 win32 炸。
for _stream in ("stdout", "stderr"):
    _s = getattr(sys, _stream, None)
    if _s is not None and hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass

#: manifest platform 名 → deps 目录名（与 build_plugin_tarballs.PLATFORMS 一致）
PLATFORM_DIRS = {"win32": "win32", "darwin": "darwin", "linux": "linux"}

#: manifest 里 platforms 字段用的友好名 → deps 目录名
FRIENDLY_PLATFORMS = {"windows": "win32", "linux": "linux", "darwin": "darwin", "macos": "darwin"}


def _log(msg: str) -> None:
    print(f"[prepare_deps] {msg}", flush=True)


def load_manifest(plugin_dir: Path) -> Optional[dict]:
    path = plugin_dir / MANIFEST_REL
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        _log(f"读取 {path} 失败: {e}")
        return None


def declared_platforms(manifest: dict) -> List[str]:
    """manifest 的 platforms 字段（友好名）转成 deps 目录名；缺省视为全平台。"""
    raw = manifest.get("platforms")
    if not raw:
        return list(PLATFORM_DIRS)
    out: List[str] = []
    for name in raw:
        key = FRIENDLY_PLATFORMS.get(str(name).strip().lower())
        if key and key not in out:
            out.append(key)
    return out


def prepare_spec(manifest: dict, platform: str) -> Optional[dict]:
    """取 manifest 里该平台的准备声明；没有则 None。"""
    deps = manifest.get("deps")
    if not isinstance(deps, dict):
        return None
    prepare = deps.get("prepare")
    if not isinstance(prepare, dict):
        return None
    spec = prepare.get(platform)
    if not isinstance(spec, dict):
        return None
    script = str(spec.get("script") or "").strip()
    if not script:
        return None
    return {"script": script, "args": [str(a) for a in (spec.get("args") or [])]}


def run_script(plugin_dir: Path, platform: str, spec: dict, check: bool) -> Tuple[bool, str]:
    """以子进程方式跑插件自带的准备脚本。"""
    script = plugin_dir / spec["script"]
    if not script.is_file():
        return False, f"准备脚本不存在: {script}"

    dest = plugin_dir / "deps" / PLATFORM_DIRS[platform]
    cmd = [
        sys.executable,
        str(script),
        "--platform",
        platform,
        "--dest",
        str(dest),
        *spec["args"],
    ]
    if check:
        cmd.append("--check")

    _log(f"  执行: {' '.join(Path(c).name if i == 1 else c for i, c in enumerate(cmd))}")
    try:
        r = subprocess.run(cmd, cwd=str(REPO_ROOT), timeout=1800)
    except subprocess.TimeoutExpired:
        return False, "准备脚本超时（30 分钟）"
    except OSError as e:
        return False, f"无法启动准备脚本: {e}"

    if r.returncode != 0:
        return False, f"退出码 {r.returncode}"
    return True, ""


def resolve_targets(plugins: str) -> List[Path]:
    """把 --plugins 参数解析成插件目录列表。支持 all / 逗号分隔。"""
    want = (plugins or "").strip()
    if not want or want == "all":
        return sorted(p for p in PLUGINS_DIR.iterdir() if (p / MANIFEST_REL).is_file())

    out: List[Path] = []
    for name in (s.strip() for s in want.split(",")):
        if not name:
            continue
        d = PLUGINS_DIR / name
        if not (d / MANIFEST_REL).is_file():
            _log(f"跳过 {name}：目录或 manifest 不存在")
            continue
        out.append(d)
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="按 manifest 声明准备插件运行环境二进制")
    ap.add_argument("--plugins", default="all", help="插件名（逗号分隔），或 all")
    ap.add_argument(
        "--platform",
        default="",
        choices=["", *PLATFORM_DIRS],
        help="目标平台，缺省按当前主机",
    )
    ap.add_argument("--check", action="store_true", help="只校验，不下载/写入")
    args = ap.parse_args(argv)

    platform = args.platform or {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "linux")
    _log(f"平台 {platform}，模式 {'校验' if args.check else '准备'}")

    targets = resolve_targets(args.plugins)
    if not targets:
        _log("没有可处理的插件")
        return 0

    done: List[str] = []
    skipped: List[str] = []
    failed: Dict[str, str] = {}

    for plugin_dir in targets:
        name = plugin_dir.name
        manifest = load_manifest(plugin_dir)
        if manifest is None:
            skipped.append(name)
            continue

        # 平台不在该插件支持范围 → 跳过（例如只支持 windows 的插件）
        if platform not in declared_platforms(manifest):
            _log(f"跳过 {name}：manifest platforms 不含 {platform}")
            skipped.append(name)
            continue

        spec = prepare_spec(manifest, platform)
        if spec is None:
            # 有该平台但没声明 deps.prepare = 纯源码插件，正常跳过
            skipped.append(name)
            continue

        _log(f"处理 {name}: {spec['script']}")
        ok, err = run_script(plugin_dir, platform, spec, args.check)
        if not ok:
            failed[name] = err
            _log(f"  失败: {err}")
        else:
            done.append(name)
            _log("  完成")

    _log("")
    _log(f"完成 {len(done)}: {', '.join(done) if done else '-'}")
    _log(f"跳过 {len(skipped)}: {', '.join(skipped) if skipped else '-'}")
    if failed:
        _log(f"失败 {len(failed)}:")
        for name, err in sorted(failed.items()):
            _log(f"  {name}: {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
