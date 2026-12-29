"""独立本机 Convex 世界和 AI Town 原版网页。"""

import hashlib
import json
import math
import shutil
import socket
import threading
from pathlib import Path

from . import NAME, capability

TITLE = "AI Town"
INTRO = ("在像素小镇观察居民、加入世界和对话。独立副本需要 Git、Node.js 22+ 和 npm。"
         "居民会自动散步和活动，连接 DriFox 模型后可开启 AI 对话。")
HELP = "https://github.com/a16z-infra/ai-town"
TROUBLE = "请检查 Node.js、npm、Convex 下载及本机后端端口。"
PORT, PATH, MODEL = 5173, "/ai-town/", True
REVISION = "9a1bd4c5896a93cba8192b82c887ac1138f60294"


def options(read, number):
    backend = int(read("backend_port", 3210))
    if not 1 <= backend <= 65534 or number in (backend, backend + 1):
        raise ValueError("Convex 端口须在 1 至 65534 之间，并与下一端口一起避开网页端口。")
    return {"backend": backend, "budget": int(read("budget", 30))}


def identify(run):
    for path in (PATH, "/"):
        try:
            if b"<title>ai town</title>" in run.get(path).lower():
                run.path = path
                return True
        except RuntimeError:
            continue
    return False


def script(run):
    # 把标题让出的高度给地图，保留原版交互区和页脚。
    css = """
    main .game-title {font-size:clamp(28px,6vh,52px);padding:10px 0 2px}
    main .game-title + div {font-size:15px;margin:6px auto 12px}
    main footer {padding:8px 18px;margin-top:8px}
    @media(min-width:800px) {
      main .game-frame {grid-template-columns:1fr minmax(228px,28%);grid-template-rows:1fr;
        height:max(350px,calc(100vh - 196px));min-height:350px}
      main .game-frame > :last-child {width:auto;padding:16px}
    }
    """
    return (f"if(location.origin === {json.dumps(run.origin)}) "
            "document.addEventListener('DOMContentLoaded',()=>{"
            f"let style=document.createElement('style');style.textContent={json.dumps(css)};"
            "document.head.appendChild(style);},{once:true});")


def install(run, work):
    git = run.program("git")
    run.program("node")
    run.program("npm")
    run.progress("正在从官方仓库获取已固定版本的 AI Town…")
    folder = work / "town"
    folder.mkdir()
    # 按需获取指定提交的源文件和像素素材，排除音轨及环境文件。
    for args in (
        ["init", "-q"],
        ["remote", "add", "origin", HELP + ".git"],
        ["config", "remote.origin.promisor", "true"],
        ["config", "remote.origin.partialclonefilter", "blob:none"],
        ["fetch", "--depth=1", "--filter=blob:none", "origin", REVISION],
        ["sparse-checkout", "set", "--no-cone", "/*", "!*.mp3", "!*.ogg", "!*.wav",
         "!*.m4a", "!*.flac", "!*.mp4", "!.env*"],
        ["checkout", "--detach", REVISION],
    ):
        run.start([git, *args], cwd=folder, env={"GIT_TERMINAL_PROMPT": "0"}, wait=True)
    head = folder / ".git/HEAD"
    if not head.is_file() or head.read_text().strip() != REVISION:
        raise RuntimeError("未能获取指定版本，请检查 Git 和 GitHub 网络连接。")
    shutil.rmtree(folder / ".git")
    for path, exclude in (("src/App.tsx", "MusicButton"), ("index.html", "plausible.io")):
        file = folder / path
        lines = file.read_text(encoding="utf-8").splitlines(True)
        file.write_text("".join(line for line in lines if exclude not in line), encoding="utf-8")
    return folder


def validate(root):
    if not all((root / file).is_file() for file in ("convex/init.ts", "src/App.tsx", "package.json")):
        raise RuntimeError("请选择包含 convex/init.ts 和 src/App.tsx 的 AI Town 目录。")


def prepare(run):
    from .managed import adapt

    for number in (run.options["backend"], run.options["backend"] + 1):
        try:
            with socket.socket() as test:
                test.bind(("127.0.0.1", number))
        except OSError as exc:
            raise RuntimeError(f"本机 Convex 端口 {number} 被占用，请在设置中更换后端端口。") from exc
    if not all((run.root / name).is_file() for name in ("node_modules/convex/bin/main.js",
                                                       "node_modules/vite/bin/vite.js")):
        run.progress("正在按锁文件安装本机网页和数据库依赖…")
        run.start([run.program("npm"), "ci", "--ignore-scripts", "--no-fund", "--no-audit"], wait=True)
    # 上游 CLI 未传 interface，后端默认监听所有网卡。只改独立副本中锁定的 CLI。
    cli = run.root / "node_modules/convex/dist/cli.bundle.cjs"
    if not cli.is_file():
        raise RuntimeError("未能安装 Convex。请检查 npm 与网络连接。")
    source = cli.read_text(encoding="utf-8")
    binding = '"--interface", "127.0.0.1", "--site-proxy-port",'
    old = '"--site-proxy-port",'
    if binding not in source:
        if source.count(old) != 1:
            raise RuntimeError("无法确认 Convex 只在本机监听，启动已取消。")
        cli.write_text(source.replace(old, binding), encoding="utf-8")
    adapt(run.root)
    stamp = run.root / ".drifox-build"
    backend = str(run.options["backend"])
    version = "town-3:" + backend
    if stamp.is_file() and stamp.read_text() == version and (run.root / "dist/index.html").is_file():
        return
    run.progress("正在构建本机小镇网页…")
    (run.root / "dist/index.html").unlink(missing_ok=True)
    run.start([run.program("node"), "node_modules/vite/bin/vite.js", "build"], wait=True,
              env={"VITE_CONVEX_URL": "http://127.0.0.1:" + backend})
    if not (run.root / "dist/index.html").is_file():
        raise RuntimeError("未完成前端构建。" + TROUBLE)
    stamp.write_text(version)


def launch(run):
    node = run.program("node")
    if run.bridge:
        run.progress("正在启动本机 Convex，首次启动需要下载数据库引擎…")
        return run.start([node, Path(__file__).with_name("launch.cjs"), run.port, run.options["backend"]],
                         env={"DRIFOX_CHAT_URL": run.bridge.origin, "DRIFOX_CHAT_TOKEN": run.bridge.ticket})
    if not (run.root / "node_modules/vite/bin/vite.js").is_file():
        raise RuntimeError("请先在已有目录安装依赖并启动 Convex，或直接复用已启动的网页。")
    return run.start([node, "node_modules/vite/bin/vite.js", "--host", "127.0.0.1",
                      "--port", run.port, "--strictPort"])


def convex(run, path, args, kind="query"):
    result = run.json("/api/" + kind, {"path": path, "args": args, "format": "json"},
                      limit=8 << 20, number=run.options["backend"])
    if result.get("status") != "success":
        raise RuntimeError("无法读取本机世界，请核对后端端口和 AI Town 版本。")
    return result.get("value")


_MODE_LOCK = threading.Lock()


def play(run, active):
    if not run.bridge:
        return
    # 连接、离开、额度用尽可能由不同线程通知，丢弃已经过期的切换。
    with _MODE_LOCK:
        if active != bool(run.bridge.remaining):
            return
        if active:
            convex(run, "testing:resume", {}, "mutation")
        convex(run, "testing:drifoxChat", {"enabled": bool(run.bridge.remaining)}, "mutation")


def news(run):
    status = convex(run, "world:defaultWorldStatus", {})
    if not status:
        raise RuntimeError("世界尚未初始化。")
    args = {"worldId": status["worldId"]}
    world = convex(run, "world:worldState", args)["world"]
    details = convex(run, "world:gameDescriptions", args)
    names = {p["playerId"]: p["name"] for p in details["playerDescriptions"]}
    players = world["players"]
    lines = [f"AI Town · {status['status']} · {len(players)} 名居民，{len(world['conversations'])} 场交谈"]
    for player in players:
        loc = player["position"]
        lines.append(f"{names.get(player['id'], player['id'])} · ({loc['x']:.1f}, {loc['y']:.1f})")
    return "\n".join(lines)


def embedding(inputs):
    """以字符和相邻字符的带符号特征哈希做本地词面召回，匹配原版 1024 维索引。"""
    if isinstance(inputs, str):
        inputs = [inputs]
    if not isinstance(inputs, list) or not 1 <= len(inputs) <= 128:
        raise ValueError
    data = []
    for index, value in enumerate(inputs):
        if not isinstance(value, str) or len(value) > 32768:
            raise ValueError
        text = " ".join(value.casefold().split())
        vec = [0] * 1024
        for i in range(len(text)):
            for token in (text[i], text[i:i + 2]):
                key = int.from_bytes(hashlib.blake2b(token.encode(), digest_size=2).digest(), "big")
                vec[key % 1024] += 1 if key & 1024 else -1
        norm = math.sqrt(sum(v * v for v in vec)) or 1
        data.append({"object": "embedding", "index": index, "embedding": [v / norm for v in vec]})
    return {"object": "list", "data": data, "model": "drifox-local",
            "usage": {"prompt_tokens": 0, "total_tokens": 0}}


def create_session():
    create = capability("engine.session")
    return create(NAME, hook_policy_id="none", permission_strategy="auto_deny", agent_runtime="builtin")


def report(page):
    page.task(lambda: news(page.run), lambda text: page.write(text, "AI Town · 小镇近况"))


ACTIONS = (("引用小镇近况", report),)
