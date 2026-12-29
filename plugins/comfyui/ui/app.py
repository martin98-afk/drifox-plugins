"""原版 ComfyUI 工作台及本机 HTTP 队列。"""

import json
import uuid
from pathlib import Path
from urllib.parse import urlencode

from . import NAME as NAME, capability as capability

TITLE = "ComfyUI"
INTRO = "用节点搭建图像工作流。可连接已运行的服务，或用 uv 安装独立副本。模型和自定义节点需另行准备。"
HELP = "https://docs.comfy.org/installation/manual_install"
TROUBLE = "请检查 Python 依赖和显卡支持，可在设置中启用「仅用 CPU 启动」。"
PORT, PATH, MODEL = 8188, "/", False


def options(read, number):
    return {"cpu": str(read("cpu", False)).lower() in ("true", "1")}


def identify(run):
    result = run.json("/api/system_stats")
    return (isinstance(result, dict) and isinstance(result.get("devices"), list)
            and isinstance(result.get("system"), dict) and bool(result["system"].get("comfyui_version")))


def empty_page(run):
    # 从空白页首次导航时部分浏览器会得到空白文档。在已确认的同源首页仅重载一次。
    return (f"location.origin === {json.dumps(run.origin)} && location.pathname === '/' && "
            "!document.title && document.body?.children.length === 1 && "
            "document.body.firstElementChild?.tagName === 'PRE' && !document.body.textContent.trim()")


def install(run, work):
    run.program("uv")
    return run.unpack("https://codeload.github.com/Comfy-Org/ComfyUI/zip/refs/tags/v0.50.0",
                      "914b7c513f268050f540cf42cd169aa4a67b2d26dad61ed0cbdb1547f0c2ba85",
                      work, "ComfyUI")


def validate(root):
    if not all((root / file).is_file() for file in ("main.py", "comfy/cli_args.py", "requirements.txt")):
        raise RuntimeError("请选择包含 main.py 和 comfy 子目录的 ComfyUI 源码目录。")


def prepare(run):
    run.python_setup("torch,comfyui_frontend_package,aiohttp")


def launch(run):
    if not run.python().is_file():
        raise RuntimeError("目录内没有 .venv。请用原来的方式启动 ComfyUI，然后重新加载。")
    return run.start([run.python(), "main.py", "--listen", "127.0.0.1", "--port", run.port,
                      "--disable-auto-launch"] + (["--cpu"] if run.options["cpu"] else []))


def outputs(history):
    for task in reversed(list(history.values())):
        for node, result in task.get("outputs", {}).items():
            for image in result.get("images", []):
                if image.get("type") == "output" and image.get("filename"):
                    yield node, {key: image.get(key, "") for key in ("filename", "subfolder", "type")}


def recent(run):
    queue = run.json("/api/queue", limit=16 << 20)
    history = run.json("/api/history?max_items=20", limit=32 << 20)
    title = f"执行中 {len(queue['queue_running'])} · 等待 {len(queue['queue_pending'])} · 最近 20 个任务"
    return title, list(outputs(history))


def save_image(run, image):
    data = run.get("/api/view?" + urlencode(image), limit=64 << 20, timeout=30)
    formats = {b"\x89PNG\r\n\x1a\n": ".png", b"\xff\xd8\xff": ".jpg"}
    ext = next((ext for sig, ext in formats.items() if data.startswith(sig)), None)
    if not ext and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext = ".webp"
    if not ext:
        raise RuntimeError("只支持取回 PNG、JPEG 和 WebP 图片。")
    folder = run.base / "results"
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / (uuid.uuid4().hex + ext)
    with file.open("xb") as target:
        target.write(data)
    return file


def browse(page):
    from .gallery import Gallery

    def choose(result):
        title, images = result
        if not images:
            page.notice(title + "，暂无输出图片。")
            return
        gallery = Gallery(page, title, images)
        if gallery.exec_():
            image = gallery.selected()
            page.task(lambda: save_image(page.run, image), lambda path: page.write(str(path)))
        gallery.deleteLater()

    page.task(lambda: recent(page.run), choose)


def submit(page):
    from PyQt5.QtWidgets import QFileDialog, QMessageBox

    file, _ = QFileDialog.getOpenFileName(page, "选择 API 格式工作流", "", "JSON (*.json)")
    if not file:
        return
    try:
        if Path(file).stat().st_size > 8 << 20:
            raise ValueError
        graph = json.loads(Path(file).read_text(encoding="utf-8-sig"))
        if not isinstance(graph, dict) or not graph or not all(
            isinstance(n, dict) and n.get("class_type") and isinstance(n.get("inputs"), dict)
            for n in graph.values()
        ):
            raise ValueError
    except (ValueError, RecursionError, OSError):
        page.notice("请选用 8 MiB 内的 API 格式 JSON。普通工作流请在原版页面中打开。")
        return
    if QMessageBox.question(page, "执行工作流", f"将 {Path(file).name} 的 {len(graph)} 个节点加入本机队列？"
                            "自定义节点会执行代码，请仅运行可信工作流。",
                            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) == QMessageBox.Yes:
        page.task(lambda: page.run.json("/api/prompt", {"prompt": graph}, timeout=30),
                  lambda result: page.notice("已加入队列 · " + result["prompt_id"]))


def demo_graph():
    """用内置节点生成两张色卡，便于首次安装后验证整条出图路径。"""
    def color(value):
        return {"class_type": "EmptyImage",
                "inputs": {"width": 512, "height": 320, "batch_size": 1, "color": value}}

    return {
        "1": color(0x129E95), "2": color(0xFF815C),
        "3": {"class_type": "ImageBatch", "inputs": {"image1": ["1", 0], "image2": ["2", 0]}},
        "4": {"class_type": "SaveImage", "inputs": {"images": ["3", 0], "filename_prefix": "DriFox-test"}},
    }


def demo(page):
    from PyQt5.QtWidgets import QMessageBox

    if QMessageBox.question(page, "运行无模型示例", "将使用内置节点在 ComfyUI 输出目录生成两张色卡。继续吗？",
                            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) == QMessageBox.Yes:
        page.task(lambda: page.run.json("/api/prompt", {"prompt": demo_graph()}, timeout=30),
                  lambda _: page.notice("示例已入队。完成后可在「更多 → 队列与出图」预览两张色卡。"))


ACTIONS = (("队列与出图", browse), ("执行 API 工作流…", submit), ("运行无模型示例…", demo))


def script(run):
    # Servo 对 mask-image 支持不完整，沿用上游同一份 SVG 图标。
    style = """
      :where(i,span,div)[class*="icon-["] {
        mask: none !important;
        background: var(--svg) center/contain no-repeat !important;
        filter: brightness(0) invert(.82);
      }
      :where(.light,.light-theme) :where(i,span,div)[class*="icon-["] {
        filter: brightness(0) invert(.18);
      }
    """
    return (f"if(location.origin === {json.dumps(run.origin)}) "
            "document.addEventListener('DOMContentLoaded',()=>{"
            f"let style=document.createElement('style');style.textContent={json.dumps(style)};"
            "document.head.appendChild(style);},{once:true});")
