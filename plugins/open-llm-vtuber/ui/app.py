"""保留原版角色、语音链与 WebSocket。凭据只在本次服务进程中可用。"""

import json
import shutil
import sys
from pathlib import Path

from . import NAME, capability

TITLE = "Open-LLM-VTuber"
INTRO = ("在原版 Live2D 页面与角色打字或语音交流。独立安装需要 uv，首次启动会下载约 1 GB 的语音识别模型。"
         "macOS 默认使用本机朗读，其他平台默认使用在线 Edge TTS。")
HELP = "https://open-llm-vtuber.github.io/docs/quick-start"
TROUBLE = "请检查 conf.yaml、语音模型下载和 Python 环境。"
PORT, PATH, MODEL = 12393, "/", True
ASK_ON_SEND = True


def web_view(parent, run):
    if sys.platform == "darwin":
        from .mac_view import MacView

        return MacView(parent, run)
    from drifox_zero.sdk import WebView

    return WebView(parent, storage_dir=run.base / "web" / str(run.port))


def options(read, number):
    return {"budget": int(read("budget", 30)),
            "local_speech": sys.platform == "darwin" and str(read("local_speech", True)).lower() in ("true", "1")}


def identify(run):
    return b"<title>open-llm-vtuber</title>" in run.get("/").lower()


def script(run):
    ws = f"ws://127.0.0.1:{run.port}/client-ws"
    controls = Path(__file__).with_name("controls.js").read_text(encoding="utf-8")
    return (f"if(location.origin === {json.dumps(run.origin)}) {{"
            f"localStorage.setItem('wsUrl', JSON.stringify({json.dumps(ws)}));"
            f"localStorage.setItem('baseUrl', JSON.stringify({json.dumps(run.origin)}));"
            + controls + "\n}")


def install(run, work):
    import yaml

    run.program("uv")
    base = "https://codeload.github.com/Open-LLM-VTuber/"
    root = run.unpack(base + "Open-LLM-VTuber/zip/refs/tags/v1.2.1",
                      "9d08c87283155c314ab12718518e32721a8b84b183ba6b7bd4f6db5a41f03c05", work, "VTuber")
    web = run.unpack(base + "Open-LLM-VTuber-Web/zip/06a659b114fff788cf0daaa86e484576db4975bf",
                     "6314de61c9c522b3b8c7f6773b65ac06a79ea9b2d19e33f20bd887fd3178fd08", work, "Live2D")
    shutil.copytree(web, root / "frontend", dirs_exist_ok=True)
    cfg = yaml.safe_load((root / "config_templates/conf.ZH.default.yaml").read_text(encoding="utf-8"))
    cfg["system_config"].update(host="127.0.0.1", port="${DRIFOX_VT_PORT}")
    agent = cfg["character_config"]["agent_config"]
    agent["agent_settings"]["basic_memory_agent"].update(llm_provider="openai_compatible_llm", use_mcpp=False)
    agent["llm_configs"]["openai_compatible_llm"].update(
        base_url="${DRIFOX_VT_URL}", llm_api_key="${DRIFOX_VT_KEY}", model="drifox-current")
    (root / "conf.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return root


def validate(root):
    if not all((root / file).is_file() for file in ("run_server.py", "conf.yaml", "frontend/index.html")):
        raise RuntimeError("请选择含 run_server.py、conf.yaml 和完整 frontend 的目录。")


def prepare(run):
    run.python_setup("fastapi,onnxruntime,pydub", locked=True, ffmpeg=True)


def launch(run):
    import yaml

    env = {}
    if not run.python().is_file():
        raise RuntimeError("目录内没有 .venv。请先自行启动服务，再重新加载。")
    if run.bridge:
        env = {"NO_PROXY": "127.0.0.1,localhost,::1", "DRIFOX_VT_PORT": str(run.port), "DRIFOX_VT_URL": run.bridge.origin + "/v1",
               "DRIFOX_VT_KEY": run.bridge.ticket}
    config = yaml.safe_load((run.root / "conf.yaml").read_text(encoding="utf-8"))["system_config"]
    expected = "${DRIFOX_VT_PORT}" if run.bridge else str(run.port)
    if config["host"] not in ("localhost", "127.0.0.1") or str(config["port"]) != expected:
        raise RuntimeError("请在 conf.yaml 使用回环地址和与插件一致的端口，或先自行启动服务。")
    run.progress("正在加载 Live2D 和语音识别模型，首次启动可能需要几分钟…")
    entry = "run_server.py"
    if run.bridge:
        env["DRIFOX_VT_LOCAL_SPEECH"] = "1" if run.options["local_speech"] else "0"
        entry = str(Path(__file__).absolute().with_name("managed_server.py"))
    return run.start([run.python(), entry], env=env)


def create_session():
    create = capability("engine.session")
    return create(NAME, hook_policy_id="none", permission_strategy="auto_deny", agent_runtime="builtin")


def transcript(path):
    if path.stat().st_size > 4 << 20:
        raise RuntimeError("记录超过 4 MiB，请改用选中文字引用。")
    entries = json.loads(path.read_text(encoding="utf-8-sig"))
    roles = {"human": "我", "ai": "伙伴"}
    lines = [f"{roles[msg['role']]}：{msg['content']}" for msg in entries
             if isinstance(msg, dict) and msg.get("role") in roles and isinstance(msg.get("content"), str)]
    if not lines:
        raise RuntimeError("该文件没有可引用的对话。")
    return "\n".join(lines)[-32000:]


def history(page):
    from PyQt5.QtWidgets import QFileDialog

    directory = page.run.root / "chat_history"
    name, _ = QFileDialog.getOpenFileName(page, "引用对话记录 · 最近 32000 字", str(directory), "JSON (*.json)")
    if name:
        page.task(lambda: transcript(Path(name)), lambda text: page.write(text, "虚拟伙伴 · 对话"))


ACTIONS = (("引用对话记录…", history),)
