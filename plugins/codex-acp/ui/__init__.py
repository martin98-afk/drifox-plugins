"""ACP v1 文本客户端。外部程序及所有协议行为由插件管理。"""

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

from app.plugins.sdk import ExternalSubAgentExecutor, caps_for


ROOT = Path(__file__).resolve().parents[1]


class Connection:
    def __init__(self, process, cancelled):
        self.process = process
        self.cancelled = cancelled
        self.serial = 0
        self.session = ""
        self.chunks = []

    async def send(self, **frame):
        data = json.dumps({"jsonrpc": "2.0", **frame}, ensure_ascii=False)
        self.process.stdin.write((data + "\n").encode())
        await self.process.stdin.drain()

    async def request(self, method, **params):
        self.serial += 1
        await self.send(id=self.serial, method=method, params=params)
        while True:
            if self.cancelled():
                if self.session:
                    await self.send(
                        method="session/cancel", params={"sessionId": self.session}
                    )
                raise RuntimeError("ACP 任务已取消")
            try:
                line = await asyncio.wait_for(self.process.stdout.readline(), 0.25)
            except TimeoutError:
                continue
            if not line:
                raise RuntimeError(
                    f"ACP 进程在 {method} 期间关闭输出，请检查程序路径、版本与登录状态"
                )
            frame = json.loads(line)
            if frame.get("jsonrpc") != "2.0":
                raise ValueError("外部程序未输出有效的 JSON-RPC 2.0 帧")
            incoming = frame.get("method")
            if not incoming and frame.get("id") == self.serial:
                if "error" in frame:
                    error = frame["error"]
                    if error.get("code") == -32000:
                        raise RuntimeError(
                            "ACP 需要登录。请在外部服务完成认证；内置 Codex 适配器可使用 codex login。"
                        )
                    raise RuntimeError(
                        f"ACP {method}: {error.get('message', '协议错误')}"
                    )
                return frame["result"]
            if incoming and "id" in frame:
                if incoming == "session/request_permission":
                    await self.send(
                        id=frame["id"], result={"outcome": {"outcome": "cancelled"}}
                    )
                else:
                    await self.send(
                        id=frame["id"],
                        error={"code": -32601, "message": "Unsupported client method"},
                    )
            elif incoming == "session/update":
                notification = frame.get("params", {})
                update = notification.get("update", {})
                content = update.get("content", {})
                if (
                    notification.get("sessionId") == self.session
                    and update.get("sessionUpdate") == "agent_message_chunk"
                    and content.get("type") == "text"
                ):
                    self.chunks.append(content["text"])


def launch_args(demo, config):
    runtime = ROOT / "deps" / sys.platform
    node = runtime / ("node.exe" if os.name == "nt" else "node")
    if demo:
        return [str(node), str(ROOT / "demo.mjs")]
    command = str(config.get("command") or "").strip()
    args = json.loads(config.get("args") or "[]")
    if not isinstance(args, list) or not all(isinstance(value, str) for value in args):
        raise ValueError("启动参数须为 JSON 字符串数组")
    if command:
        executable = shutil.which(os.path.expanduser(command))
        if not executable:
            raise ValueError(f"找不到 Codex ACP 程序 {command}")
        return [executable, *args]
    entry = runtime / "node_modules/@agentclientprotocol/codex-acp/dist/index.js"
    if not node.is_file() or not entry.is_file():
        raise ValueError("插件缺少当前平台的运行依赖，请从插件市场重新安装 Codex ACP 外部子代理")
    return [str(node), str(entry), *args]


class StdioExecutor(ExternalSubAgentExecutor):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        demo = self.executor_spec.get("demo") is True
        # 创建执行器在派发线程中进行，设置查询不在协议工作线程访问 Qt。
        read = (
            None
            if demo
            else caps_for("plugin.config.read", plugin="codex-acp", surface="ui")
        )
        self.argv = launch_args(demo, (read() or {}) if read else {})

    def execute_turn(self, messages, model):
        return asyncio.run(self.exchange(messages, model))

    async def exchange(self, messages, model):
        cwd = str(Path(getattr(self, "thread_cwd", "") or os.getcwd()).resolve())
        process = await asyncio.create_subprocess_exec(
            *self.argv,
            cwd=cwd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=4 * 1024 * 1024,
        )
        connection = Connection(process, lambda: self.cancelled)
        try:
            async with asyncio.timeout(300):
                hello = await connection.request(
                    "initialize",
                    protocolVersion=1,
                    clientCapabilities={},
                    clientInfo={"name": "drifox-codex-acp", "version": "0.2.0"},
                )
                if hello.get("protocolVersion") != 1:
                    raise ValueError("外部程序不支持 ACP v1")
                session = await connection.request(
                    "session/new", cwd=cwd, mcpServers=[]
                )
                connection.session = session["sessionId"]
                if model:
                    option = next(
                        (
                            item
                            for item in session.get("configOptions") or []
                            if item.get("category") == "model"
                            or item.get("id") == "model"
                        ),
                        None,
                    )
                    if option:
                        await connection.request(
                            "session/set_config_option",
                            sessionId=connection.session,
                            configId=option["id"],
                            value=model,
                        )
                    elif session.get("models"):
                        await connection.request(
                            "session/set_model",
                            sessionId=connection.session,
                            modelId=model,
                        )
                    else:
                        raise ValueError(
                            "ACP 服务未提供模型选择，请留空模型使用服务默认值"
                        )
                blocks = []
                for message in messages:
                    content = message.get("content", "")
                    if not isinstance(content, str):
                        content = json.dumps(content, ensure_ascii=False)
                    blocks.append(
                        {"type": "text", "text": f"[{message['role']}]\n{content}"}
                    )
                reply = await connection.request(
                    "session/prompt", sessionId=connection.session, prompt=blocks
                )
                if reply.get("stopReason") != "end_turn":
                    raise RuntimeError(f"ACP 回合提前结束：{reply.get('stopReason')}")
                return "".join(connection.chunks)
        except TimeoutError as exc:
            raise RuntimeError("ACP 回合超过 300 秒") from exc
        finally:
            process.stdin.close()
            try:
                await asyncio.wait_for(process.wait(), 1)
            except TimeoutError:
                if process.returncode is None:
                    process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), 2)
                except TimeoutError:
                    process.kill()
                    await process.wait()


def register_ui(registry):
    registry.register_subagent_executor("codex-acp", "codex-acp", StdioExecutor)
