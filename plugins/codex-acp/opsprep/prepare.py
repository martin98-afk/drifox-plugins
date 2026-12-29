"""构建纯 JS 的 Codex 和 Claude ACP 适配器依赖到 deps/adapter（非平台目录，三平台共用 -all.tar.gz）。

不随包下载 Node（改由 dependencies.plugins["node-runtime"] 提供），也不随包塞入 523MB 的
@openai/codex 平台胖二进制（运行时优先复用用户机器已有的 codex，缺失时首次安装到插件持久缓存目录）。
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(Path(__file__).resolve().parents[1])


def resolve_npm():
    npm = shutil.which("npm.cmd") if sys.platform == "win32" else shutil.which("npm")
    return npm or shutil.which("npm")


def prepare(dest: Path):
    adapter_dest = dest / "adapter"
    tmp_dir = dest / "_adapter_build_tmp"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True)
    for name in ("package.json", "package-lock.json"):
        shutil.copy2(ROOT / "adapter" / name, tmp_dir / name)

    npm = resolve_npm()
    if not npm:
        raise RuntimeError("构建环境找不到 npm（请在 windows/ubuntu/macos 官方 runner 或装好 node-runtime 后运行）")

    subprocess.run(
        [
            npm,
            "ci",
            "--omit=dev",
            "--omit=optional",
            "--omit=peer",
            "--ignore-scripts",
            "--no-bin-links",
            "--no-audit",
            "--no-fund",
        ],
        cwd=str(tmp_dir),
        check=True,
        timeout=600,
    )
    if adapter_dest.exists():
        shutil.rmtree(adapter_dest)
    tmp_dir.rename(adapter_dest)


def check(dest: Path):
    adapter_dir = dest / "adapter"
    entry = adapter_dir / "node_modules" / "@agentclientprotocol" / "codex-acp" / "dist" / "index.js"
    if not entry.is_file():
        raise FileNotFoundError(f"适配器入口不存在：{entry}")
    claude = adapter_dir / "node_modules/@agentclientprotocol/claude-agent-acp/dist/index.js"
    if not claude.is_file():
        raise FileNotFoundError(f"Claude 适配器入口不存在：{claude}")
    vendor_dir = adapter_dir / "node_modules" / "@openai"
    if vendor_dir.is_dir():
        for sub in vendor_dir.iterdir():
            if sub.is_dir() and sub.name != "codex":
                raise RuntimeError(f"适配器目录混入平台子包：{sub}")
    total = sum(p.stat().st_size for p in adapter_dir.rglob("*") if p.is_file())
    if total > 40 * 1024 * 1024:
        raise RuntimeError(f"纯 JS 适配器体积异常（{total / 1048576:.1f} MB > 40 MB），疑似混入平台二进制")
    print(f"[prepare deps] codex-acp pure-JS adapter ready: {total / 1048576:.2f} MB at {adapter_dir}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--platform", required=True, choices=["win32", "darwin", "linux"])
    parser.add_argument("--dest", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not args.check:
        prepare(args.dest)
    check(args.dest)
