"""由发布矩阵准备 Node.js 和 npm 锁定的 Codex ACP 运行依赖。"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "24.23.0"
# 对应 Node.js 官方 v24.23.0/SHASUMS256.txt。
ARCHIVES = {
    "darwin": (
        "darwin-arm64.tar.gz",
        "fceeebf57c1f4f18aa6aa92114e60e3a55fa8a31210fffac52a2886b24a957c6",
    ),
    "linux": (
        "linux-x64.tar.xz",
        "2fc22187ff0f84142061112bb34fa8e1f5161172f0735b8aa98ba45917fa2369",
    ),
    "win32": (
        "win-x64.zip",
        "7f8cb5585b380e593928948c25f94dedea987f5f5a8d51fbbf3b2a1511cc8772",
    ),
}


def prepare(dest, system, node):
    suffix, expected = ARCHIVES[system]
    name = f"node-v{VERSION}-{suffix}"
    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder) / name
        subprocess.run(
            [
                "curl",
                "-fLsS",
                "--retry",
                "3",
                "--max-time",
                "300",
                "-o",
                archive,
                f"https://nodejs.org/dist/v{VERSION}/{name}",
            ],
            check=True,
        )
        with archive.open("rb") as src:
            if hashlib.file_digest(src, "sha256").hexdigest() != expected:
                raise ValueError(f"Node.js 归档校验失败 {name}")
        dest.mkdir(parents=True, exist_ok=True)
        windows = system == "win32"
        prefix = name.split(".tar.")[0].removesuffix(".zip")
        with zipfile.ZipFile(archive) if windows else tarfile.open(archive) as bundle:
            for member, target in [
                (("node.exe" if windows else "bin/node"), node),
                ("LICENSE", dest / "NODE-LICENSE"),
            ]:
                path = f"{prefix}/{member}"
                stream = bundle.open(path) if windows else bundle.extractfile(path)
                with stream, target.open("wb") as out:
                    shutil.copyfileobj(stream, out)
        node.chmod(0o755)
    for name in ["package.json", "package-lock.json"]:
        shutil.copy2(ROOT / "adapter" / name, dest / name)
    subprocess.run(
        [
            shutil.which("npm.cmd" if system == "win32" else "npm") or "npm",
            "ci",
            "--omit=dev",
            "--include=optional",
            "--ignore-scripts",
            "--no-bin-links",
            "--no-audit",
            "--no-fund",
        ],
        cwd=dest,
        check=True,
    )


def check(dest, node):
    modules = dest / "node_modules"
    subprocess.run(
        [node, modules / "@openai/codex/bin/codex.js", "--version"],
        check=True,
        timeout=30,
    )
    hello = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": 1, "clientCapabilities": {}},
    }
    # 真实协议握手。等到第一条响应后关闭输入，避免 EOF 抢在异步握手之前。
    import asyncio

    async def exchange():
        proc = await asyncio.create_subprocess_exec(
            node,
            modules / "@agentclientprotocol/codex-acp/dist/index.js",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )
        try:
            proc.stdin.write((json.dumps(hello) + "\n").encode())
            await proc.stdin.drain()
            reply = json.loads(await asyncio.wait_for(proc.stdout.readline(), 30))
            if (
                reply.get("id") != 1
                or reply.get("result", {}).get("protocolVersion") != 1
            ):
                raise RuntimeError(f"ACP 握手失败 {reply}")
        finally:
            proc.stdin.close()
            try:
                await asyncio.wait_for(proc.wait(), 5)
            except TimeoutError:
                proc.kill()
                await proc.wait()

    asyncio.run(exchange())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--platform", required=True, choices=ARCHIVES)
    parser.add_argument("--dest", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.platform != sys.platform:
        parser.error("请在目标平台运行")
    node = args.dest / ("node.exe" if args.platform == "win32" else "node")
    if args.check:
        check(args.dest, node)
    else:
        prepare(args.dest, args.platform, node)
