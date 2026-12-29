"""独立副本的启动入口。仅在这次子进程中适配默认朗读和连接错误。"""

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path


class InitialMessages:
    """保留握手和角色消息，忽略 v1.2.1 在连接时强制开启麦克风的指令。"""

    def __init__(self, socket):
        self.socket = socket

    async def send_text(self, text):
        if json.loads(text) != {"type": "control", "text": "start-mic"}:
            await self.socket.send_text(text)


def local_speech(engine, text, file_name_no_ext=None):
    """默认角色用 macOS 本机语音。经标准输入传文字，不放入进程参数。"""
    output = Path(engine.generate_cache_file_name(file_name_no_ext, "wav"))
    try:
        # 防止角色文本里的 macOS 朗读控制指令改变音量或语速。
        plain = text.replace("[[", "").replace("]]", "")
        for voice in (["-v", "Tingting"], []):
            result = subprocess.run(
                ["/usr/bin/say", *voice, "--file-format=WAVE", "--data-format=LEI16@22050",
                 "-o", str(output)],
                input=plain.encode("utf-8"), stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=60, check=False,
            )
            if result.returncode == 0 and output.is_file() and output.stat().st_size > 44:
                return str(output)
    except (OSError, subprocess.TimeoutExpired):
        pass
    output.unlink(missing_ok=True)
    return None


def main():
    sys.path.insert(0, str(Path.cwd()))
    if sys.platform == "darwin" and os.environ.get("DRIFOX_VT_LOCAL_SPEECH") == "1":
        from src.open_llm_vtuber.tts.edge_tts import TTSEngine

        TTSEngine.generate_audio = local_speech

    from src.open_llm_vtuber.agent.stateless_llm.openai_compatible_llm import AsyncLLM
    from src.open_llm_vtuber.websocket_handler import WebSocketHandler

    initial = WebSocketHandler._send_initial_messages

    async def greet(self, websocket, *args, **kwargs):
        await initial(self, InitialMessages(websocket), *args, **kwargs)

    WebSocketHandler._send_initial_messages = greet

    original = AsyncLLM.chat_completion

    async def chat(self, *args, **kwargs):
        async for part in original(self, *args, **kwargs):
            if (self.base_url == os.environ.get("DRIFOX_VT_URL") and isinstance(part, str)
                    and part.startswith("Error calling the chat endpoint:")):
                yield "未能获得回复，请查看 DriFox 顶部的模型连接提示。"
            else:
                yield part

    AsyncLLM.chat_completion = chat
    runpy.run_path("run_server.py", run_name="__main__")


if __name__ == "__main__":
    main()
