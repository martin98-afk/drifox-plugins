"""Pi Coding Agent owns inference, native tools, continuations and process lifetime."""

from contextvars import copy_context
import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from loguru import logger

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "adapter"
PLATFORM = "win32" if os.name == "nt" else sys.platform


def _find_node():
    runtime = ROOT.parent / "node-runtime" / "deps" / PLATFORM
    bundled = runtime / ("node.exe" if os.name == "nt" else "bin/node")
    for node in (str(bundled), shutil.which("node")):
        if not node:
            continue
        try:
            result = subprocess.run(
                [node, "--version"], capture_output=True, text=True, timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            version = tuple(map(int, result.stdout.strip().lstrip("v").split(".")[:2]))
            if result.returncode == 0 and version >= (22, 19):
                return node
        except (OSError, ValueError, subprocess.TimeoutExpired):
            continue
    raise RuntimeError("Pi 需要 Node.js >= 22.19，请在社区市场安装并启用 Node.js + npm 运行时")


def _adapter_entry():
    for root in (ROOT / "deps" / PLATFORM / "pi-adapter", ADAPTER):
        entry = root / "loop.mjs"
        if entry.is_file() and (root / "node_modules/@earendil-works/pi-coding-agent/package.json").is_file():
            return entry
    raise RuntimeError("未找到随包的 Pi SDK，请从社区市场重新安装 Pi Coding Agent")


class _Process:
    def __init__(self):
        entry = _adapter_entry()
        node = _find_node()
        self.directory = tempfile.TemporaryDirectory(prefix="drifox-pi-")
        env = {
            k: os.environ[k]
            for k in (
                "PATH",
                "SystemRoot",
                "TEMP",
                "TMP",
                "TMPDIR",
                "LANG",
                "HOME",
                "USERPROFILE",
            )
            if k in os.environ
        }
        env.update(PI_CODING_AGENT_DIR=self.directory.name, PI_SKIP_VERSION_CHECK="1")
        env["PATH"] = os.pathsep.join((str(Path(node).parent), env.get("PATH", "")))
        self.adapter_source = entry.read_text(encoding="utf-8")
        self.process = subprocess.Popen(
            [node, str(entry)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
            cwd=entry.parent,
            start_new_session=os.name != "nt",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.events = queue.Queue(maxsize=256)
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        try:
            for line in self.process.stdout:
                while not self.closed.is_set():
                    try:
                        self.events.put(line, timeout=0.25)
                        break
                    except queue.Full:
                        continue
        finally:
            self.closed.set()

    def write(self, data):
        self.process.stdin.write(json.dumps(data, ensure_ascii=False) + "\n")
        self.process.stdin.flush()

    def close(self):
        self.closed.set()
        if self.process.poll() is None:
            try:
                if os.name != "nt":
                    os.killpg(self.process.pid, signal.SIGKILL)
                else:
                    self.process.kill()
            except ProcessLookupError:
                pass
        self.process.wait()
        self.process.stdin.close()
        self.thread.join(timeout=1)
        self.process.stdout.close()
        self.directory.cleanup()


class _Idle:
    """只在同代、同会话复用 Node，重建 SDK 会话以接受最新模型、权限和分支历史。"""

    def __init__(self, process):
        self.lock = threading.Lock()
        self.process = process
        self.timer = threading.Timer(45, self.expire)
        self.timer.daemon = True
        self.timer.start()

    def take(self):
        with self.lock:
            self.timer.cancel()
            proc, self.process = self.process, None
        if proc and proc.closed.is_set():
            proc.close()
            return None
        return proc

    def expire(self):
        proc = self.take()
        if proc:
            proc.close()


class PiSession:
    def __init__(self, config, services):
        self.config = dict(config)
        self.state = self.config.pop("state", {})
        self.services = services
        self.process = None
        self.stop = threading.Event()

    def start(self):
        self.thread = threading.Thread(
            target=copy_context().run, args=(self.run,), name="PiSession", daemon=True
        )
        self.thread.start()

    def interrupt(self):
        self.stop.set()

    def dispose(self):
        self.interrupt()

    def run(self):
        error = ""
        try:
            if not self.services.cancelled():
                idle = self.state.pop("process", None)
                if isinstance(idle, _Idle):
                    self.process = idle.take()
                    if self.process and self.process.adapter_source != (ADAPTER / "loop.mjs").read_text(encoding="utf-8"):
                        self.process.close()
                        self.process = None
                if not self.process:
                    self.process = _Process()
                if not self.config["cwd"]:
                    self.config["cwd"] = self.process.directory.name
                self._drive(self.services.model_info())
                if (
                    not self.stop.is_set()
                    and not self.services.cancelled()
                    and self.config.get("session_id")
                    and not self.config.get("temporary")
                ):
                    self.state["process"] = _Idle(self.process)
                    self.process = None
        except Exception as exc:
            error = str(exc) or type(exc).__name__
            logger.warning(f"[PiRuntime] {error}")
        finally:
            try:
                if self.process:
                    self.process.close()
            finally:
                self._finish(error)

    def _finish(self, error):
        try:
            if error and not self.services.cancelled():
                self.services.hook(
                    "PostAssistantMessage", {"error": error, "assistant_response": ""}
                )
            if self.services.cancelled():
                self.services.hook("Stop", {"reason": "cancelled"})
        finally:
            self.services.close(error)

    def _drive(self, model):
        proc = self.process
        sid = self.config["session_id"][:12]
        logger.info(
            f"[PiRuntime] createAgentSession session={sid} pid={proc.process.pid} native={self.config['native']}"
        )
        stopped = False
        last = ""
        # 避免把 UI 附件、审批对象和插件私有状态带出宿主。
        keys = ("role", "content", "name", "tool_calls", "tool_call_id", "success")
        messages = [{k: m[k] for k in keys if k in m} for m in self.config["messages"]]
        proc.write(
            {
                "config": dict(
                    cwd=self.config["cwd"],
                    tools=[
                        {k: tool[k] for k in ("name", "description", "parameters") if k in tool}
                        for tool in self.config["tools"]
                    ],
                    native=self.config["native"],
                    messages=messages,
                    model=model,
                )
            }
        )
        deadline = time.monotonic() + 210
        while not self.stop.is_set() and not self.services.cancelled():
            try:
                msg = json.loads(proc.events.get(timeout=0.1))
            except queue.Empty:
                if proc.closed.is_set():
                    raise RuntimeError("Pi 进程意外退出")
                if time.monotonic() > deadline:
                    raise TimeoutError("Pi 长时间未返回事件")
                continue
            if msg.get("done"):
                return
            if "error" in msg:
                raise RuntimeError(msg["error"])
            if "event" in msg:
                event = msg["event"]
                self.services.emit(event)
                if event["type"] == "assistant":
                    last = event.get("text", "")
                    self.services.hook(
                        "PostAssistantMessage", {"assistant_response": last}
                    )
            elif "native" in msg:
                logger.info(
                    f"[PiRuntime] native session={sid} pid={proc.process.pid} tool={msg['native']}"
                )
            elif msg.get("kind") == "complete":
                request = msg["args"]
                logger.info(f"[PiRuntime] DriFox model session={sid} provider=host")
                while True:
                    if self.stop.is_set() or self.services.cancelled():
                        return
                    reply = self.services.complete(
                        request["messages"], request["tools"]
                    )
                    if not reply.get("retry"):
                        break
                    self.services.hook("PreAssistantMessage", {})
                proc.write(
                    {
                        "id": msg["id"],
                        **{
                            k: reply.get(k)
                            for k in ("text", "reasoning", "calls", "usage")
                        },
                    }
                )
            elif msg.get("kind") == "before_model":
                self.services.hook("PreAssistantMessage", {})
                self.services.emit(dict(type="thinking"))
                proc.write({"id": msg["id"], "messages": self.services.pending()})
            elif msg.get("kind") == "after_tool":
                response = self.services.hook(
                    "PostToolUse", {"id": msg["id"], **msg["args"]}
                )
                proc.write({"id": msg["id"], **response})
            elif msg.get("kind") == "pending":
                if not stopped:
                    self.services.hook(
                        "Stop",
                        {
                            "last_assistant_message": last,
                            "reason": "completed",
                            "stop_hook_active": False,
                        },
                    )
                    stopped = True
                else:
                    proc.write({"id": msg["id"], "messages": []})
                    continue
                fetch = getattr(self.services, "pending", None)
                proc.write({"id": msg["id"], "messages": fetch() if fetch else []})
            elif msg.get("kind") in ("invoke", "authorize"):
                if msg["kind"] == "invoke":
                    logger.info(
                        f"[PiRuntime] external session={sid} tool={msg['name']}"
                    )
                    fn = self.services.invoke
                else:
                    fn = self.services.authorize
                before = self.services.hook("PreToolUse", {"id": msg["id"]})
                if reason := before.get("blocked"):
                    response = {"ok": False, "content": reason}
                else:
                    route = before.get("target", {})
                    target = route.get("name", msg["name"])
                    args = route.get("arguments", msg["args"])
                    if route:
                        fn = (
                            self.services.authorize
                            if route["native"]
                            else self.services.invoke
                        )
                    response = fn(msg["id"], target, args)
                    if route.get("native") and response.get("ok"):
                        response["target"] = route
                # 授权 context 属于宿主，可能包含 Python 文件历史回调。
                proc.write({
                    "id": msg["id"],
                    **{k: response[k] for k in ("ok", "content", "end_turn", "target") if k in response},
                })
            else:
                raise RuntimeError("Pi 返回未知事件")
            deadline = time.monotonic() + 210


class PiRuntime:
    id = "pi-agent-runtime"
    label = "Pi Coding Agent"
    # 写入与编辑由宿主执行，以保留授权路径和文件历史事务。
    native_tools = ("read", "bash", "grep")

    @staticmethod
    def prepare_input(prepare):
        from threading import Thread
        from contextvars import copy_context

        events = ("UserPromptSubmit", "PreUserMessage", "PostUserMessage")
        Thread(
            target=copy_context().run,
            args=(prepare, events),
            daemon=True,
            name="RuntimeInput",
        ).start()

    create_session = staticmethod(PiSession)


def register(pool):
    pool["runtime.register"](PiRuntime())
