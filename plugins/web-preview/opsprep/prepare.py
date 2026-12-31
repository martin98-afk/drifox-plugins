"""构建市场包时安装锁定的网页驱动。Node 由上游插件提供。"""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--platform", required=True, choices=["win32", "linux", "darwin"])
    parser.add_argument("--dest", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    target = args.dest.resolve() / "preview"
    if not args.check:
        source = Path(__file__).resolve().parents[1] / "adapter"
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            for name in ("package.json", "package-lock.json"):
                shutil.copyfile(source / name, Path(tmp) / name)
            npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
            if not npm:
                parser.error("构建需要 npm")
            subprocess.run(
                [npm, "ci", "--omit=dev", "--ignore-scripts", "--no-bin-links", "--no-audit", "--no-fund"],
                cwd=tmp,
                check=True,
                timeout=300,
            )
            if target.exists():
                shutil.rmtree(target)
            Path(tmp).rename(target)
    subprocess.run(
        [
            "node",
            "-e",
            "for(const dep of Object.keys(require('./package.json').dependencies))require('./node_modules/'+dep)",
        ],
        cwd=target,
        check=True,
        timeout=30,
    )


if __name__ == "__main__":
    main()
