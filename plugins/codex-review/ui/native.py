"""单次 Codex 原生审查。进程和沙箱只属于本次任务，所有阻塞操作在后台执行。"""

from __future__ import annotations

import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path


class Cancelled(Exception):
    """用户停止或视图已销毁。"""


def executable(name: str, override: str = "") -> str:
    home = Path.home()
    if override:
        path = Path(override).expanduser()
        if path.is_absolute() and shutil.which(str(path)):
            return str(path)
        raise ValueError(f"找不到程序，请检查 {name} 的绝对路径。")
    dirs = [Path(p) for p in os.get_exec_path() if p and os.path.isabs(p)]
    dirs.extend(home / p for p in (".local/bin", ".npm-global/bin", ".volta/bin", ".bun/bin", ".cargo/bin"))
    if sys.platform == "win32":
        dirs.extend((home / "AppData/Roaming/npm", home / "scoop/shims", Path("C:/Program Files/Git/cmd")))
    else:
        dirs.extend(map(Path, ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"]))
    candidates = [p / name for p in dirs if p != Path.cwd()]
    if name == "codex" and sys.platform == "darwin":
        for folder in (Path("/Applications"), home / "Applications"):
            candidates.extend(
                (
                    folder / "Codex.app/Contents/Resources/codex",
                    folder / "ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
                )
            )
    for candidate in candidates:
        if found := shutil.which(str(candidate)):
            return found
    if name == "git":
        raise RuntimeError("未找到 Git，请安装 Git 或启用内置 Git 运行时。")
    raise RuntimeError("未找到 Codex。请安装 Codex CLI 并运行 codex login，或在插件设置中指定程序路径。")


def _read(stream, messages):
    try:
        for line in stream:
            try:
                packet = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if isinstance(packet, dict):
                messages.put(packet)
    finally:
        messages.put(None)


def _shutdown(process):
    try:
        process.stdin.close()
    except OSError:
        pass
    try:
        process.wait(timeout=0.6)
    except subprocess.TimeoutExpired:
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGTERM)
            else:
                process.terminate()
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            process.wait()
        except ProcessLookupError:
            pass


def _error(error):
    reason = str(error.get("message") or "未能启动代码审查")
    if any(term in reason.lower() for term in ("unauthorized", "not logged", "401", "authentication")):
        return "请在终端运行 codex login 登录后重试。"
    return reason[:1800]


def review(root, target, stop, update, *, binary="", timeout=1800):
    """调用 review/start，只接受本线程本轮完成的报告。"""
    if stop.is_set():
        raise Cancelled
    command = executable("codex", binary)
    update("正在连接 Codex…")
    with subprocess.Popen(
        [command, "app-server"],
        cwd=root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=os.name == "posix",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        inbox = queue.SimpleQueue()
        reader = threading.Thread(target=_read, args=(process.stdout, inbox), daemon=True)
        reader.start()

        def send(method, params, key=None):
            data = {"method": method, "params": params}
            if key is not None:
                data["id"] = key
            process.stdin.write((json.dumps(data, ensure_ascii=False) + "\n").encode())
            process.stdin.flush()

        def interrupt():
            if turn_id and process.poll() is None:
                try:
                    send("turn/interrupt", {"threadId": thread_id, "turnId": turn_id}, 4)
                except OSError:
                    pass

        thread_id = turn_id = report = last_message = ""
        deadline = time.monotonic() + timeout
        try:
            send("initialize", {"clientInfo": {"name": "drifox_review", "version": "1.0.1"}}, 1)
            while True:
                if stop.is_set():
                    interrupt()
                    raise Cancelled
                if time.monotonic() > deadline:
                    interrupt()
                    raise TimeoutError("审查超时，已停止。请缩小范围后重试。")
                try:
                    packet = inbox.get(timeout=0.1)
                except queue.Empty:
                    continue
                if packet is None:
                    raise RuntimeError("Codex 提前退出。请检查 codex login status 和 CLI 版本。")
                key, method = packet.get("id"), packet.get("method")
                if method and key is not None:
                    # 不向模型批准额外权限，也不执行客户端工具。
                    reply = {"id": key, "error": {"code": -32601, "message": "只读审查不支持此请求"}}
                    process.stdin.write((json.dumps(reply) + "\n").encode())
                    process.stdin.flush()
                    continue
                if packet.get("error"):
                    raise RuntimeError(_error(packet["error"]))
                result = packet.get("result") or {}
                if key == 1:
                    send("initialized", {})
                    send(
                        "thread/start",
                        {
                            "cwd": str(root),
                            "sandbox": "read-only",
                            "approvalPolicy": "never",
                            "ephemeral": True,
                        },
                        2,
                    )
                elif key == 2:
                    thread = result["thread"]
                    if (
                        result["sandbox"]["type"] != "readOnly"
                        or result["approvalPolicy"] != "never"
                        or not thread["ephemeral"]
                        or Path(thread["cwd"]).resolve() != Path(root).resolve()
                    ):
                        raise RuntimeError("Codex 未使用预期的只读工作树和临时会话，已停止。")
                    thread_id = thread["id"]
                    update("正在启动审查…")
                    send("review/start", {"threadId": thread_id, "delivery": "inline", "target": target}, 3)
                elif key == 3:
                    turn_id = result["turn"]["id"]
                    update("正在审查代码")
                params = packet.get("params") or {}
                if not turn_id or params.get("threadId") != thread_id:
                    continue
                turn = params.get("turn") or {}
                if (params.get("turnId") or turn.get("id")) != turn_id:
                    continue
                if method == "error":
                    if params.get("willRetry"):
                        update("正在重新连接…")
                        continue
                    raise RuntimeError(_error(params.get("error") or {}))
                item = params.get("item") or {}
                kind = item.get("type")
                if method == "item/started" and kind == "commandExecution":
                    update(str(item.get("command") or "正在检查更改")[:240])
                if method == "item/completed":
                    if kind == "exitedReviewMode":
                        report = item.get("review") or ""
                    elif kind == "agentMessage":
                        last_message = item.get("text") or ""
                if method == "turn/completed":
                    if turn.get("status") == "interrupted":
                        raise Cancelled
                    if turn.get("status") != "completed" or turn.get("error"):
                        raise RuntimeError(_error(turn.get("error") or {}))
                    for entry in turn.get("items") or []:
                        if entry.get("type") == "exitedReviewMode":
                            report = entry.get("review") or report
                        if entry.get("type") == "agentMessage":
                            last_message = entry.get("text") or last_message
                    output = (report or last_message).strip()
                    if not output:
                        raise RuntimeError("Codex 未返回审查报告，请重试。")
                    return output
        finally:
            _shutdown(process)
            reader.join(1)
