"""Vendor the locked Pi SDK into the marketplace tarball, never at runtime."""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


ADAPTER = Path(__file__).resolve().parents[1] / "adapter"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", required=True, choices=("win32", "linux", "darwin"))
    parser.add_argument("--dest", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    node = shutil.which("node")
    if not node:
        parser.error("构建需要 Node.js >= 22.19")
    env = dict(os.environ, PI_SKIP_VERSION_CHECK="1")
    subprocess.run(
        [node, "-e", "const [a,b]=process.versions.node.split('.').map(Number); process.exit(a>22 || a===22 && b>=19 ? 0 : 1)"],
        check=True, timeout=30,
    )

    def check(root):
        subprocess.run(
            [node, str(root / "loop.mjs")], cwd=root, env=env,
            stdin=subprocess.DEVNULL, check=True, timeout=30,
        )

    dest = args.dest.resolve() / "pi-adapter"
    if args.check:
        check(dest)
        return
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        parser.error("构建需要 npm")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pi-sdk-", dir=dest.parent) as tmp:
        root = Path(tmp) / "pi-adapter"
        root.mkdir()
        for name in ("loop.mjs", "package.json", "package-lock.json"):
            shutil.copy2(ADAPTER / name, root / name)
        subprocess.run(
            [npm, "ci", "--omit=dev", "--ignore-scripts", "--no-bin-links", "--no-audit", "--no-fund"],
            cwd=root, env=env, check=True, timeout=600,
        )
        check(root)
        if dest.exists():
            shutil.rmtree(dest)
        root.rename(dest)


if __name__ == "__main__":
    main()
