"""验证应用适配层，不启动第三方服务。"""

import asyncio
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

spec = importlib.util.spec_from_file_location("open_llm_vtuber_test_ui", Path(__file__).parents[1] / "ui/__init__.py")
sys.modules[spec.name] = package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)
from open_llm_vtuber_test_ui import app, managed_server  # noqa: E402


class PartnerTests(unittest.TestCase):
    def test_custom_websocket(self):
        run = Mock(origin="http://127.0.0.1:14321", port=14321)
        src = app.script(run)
        self.assertIn('location.origin === "http://127.0.0.1:14321"', src)
        self.assertIn("ws://127.0.0.1:14321/client-ws", src)
        self.assertNotIn("12393", src)
        self.assertIn("data-drifox-send", src)
        self.assertNotIn("getUserMedia", src)

    def test_connection_does_not_activate_microphone(self):
        socket = AsyncMock()
        start = managed_server.InitialMessages(socket)
        asyncio.run(start.send_text('{"text":"start-mic", "type":"control"}'))
        socket.send_text.assert_not_called()
        message = '{"type":"full-text","text":"start-mic"}'
        asyncio.run(start.send_text(message))
        socket.send_text.assert_awaited_once_with(message)

    def test_speech_uses_stdin_and_a_nonempty_wav(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "tts.wav"
            engine = Mock()
            engine.generate_cache_file_name.return_value = str(wav)

            def speak(args, **kwargs):
                self.assertNotIn("收到", args)
                self.assertEqual(kwargs["input"].decode(), "收到")
                wav.write_bytes(b"RIFF" + bytes(60))
                return Mock(returncode=0)

            with patch.object(managed_server.subprocess, "run", side_effect=speak):
                self.assertEqual(managed_server.local_speech(engine, "收到"), str(wav))
            with patch.object(managed_server.subprocess, "run", side_effect=OSError):
                self.assertIsNone(managed_server.local_speech(engine, "失败"))
                self.assertFalse(wav.exists())

    def test_only_managed_server_gets_adapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Mock(root=Path(tmp), port=12393, options={"local_speech": True})
            run.python.return_value = Path(sys.executable)
            for managed in (True, False):
                run.bridge = Mock(origin="http://127.0.0.1:9000", ticket="test") if managed else None
                port = "'${DRIFOX_VT_PORT}'" if managed else "12393"
                (run.root / "conf.yaml").write_text(f"system_config: {{host: localhost, port: {port}}}")
                app.launch(run)
                argv = run.start.call_args.args[0]
                env = run.start.call_args.kwargs["env"]
                if managed:
                    self.assertEqual(Path(argv[-1]).name, "managed_server.py")
                    self.assertEqual(env["DRIFOX_VT_LOCAL_SPEECH"], "1")
                else:
                    self.assertEqual(argv[-1], "run_server.py")
                    self.assertEqual(env, {})

    def test_only_visible_roles_returned(self):
        path = Mock()
        path.stat.return_value.st_size = 100
        path.read_text.return_value = ('[{"role":"metadata","content":"hidden"},'
                                       '{"role":"ai","content":"你好"},{"role":"human","content":"早"}]')
        self.assertEqual(app.transcript(path), "伙伴：你好\n我：早")

    def test_external_config_must_be_loopback(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Mock(root=Path(tmp), port=12393, bridge=None)
            (run.root / "conf.yaml").write_text("system_config: {host: 0.0.0.0, port: 12393}")
            with self.assertRaises(RuntimeError):
                app.launch(run)
            run.start.assert_not_called()
