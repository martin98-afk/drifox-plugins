"""ACP v1 客户端。外部程序、协议协商、权限策略、超时预算与进度透传由插件管理。"""

import asyncio
import json
import math
import os
import shutil
import sys
import time
from pathlib import Path

from drifox_zero.sdk import ExternalSubAgentExecutor, caps_for


ROOT = Path(__file__).resolve().parents[1]
# Codex 首 token 思考 + 首轮工具探索常常就需要 3 分钟、首份代码落盘约 5 分钟；
# 旧版写死 asyncio.timeout(300) 会在草稿刚写完时腰斩任务。默认总预算 25 分钟
# （宿主 execute_turn 包裹于 _in_flight_phase，在途硬上限 IN_FLIGHT_MAX_SECONDS=1800 秒，
# 1500 秒落在豁免范围内），另加 15 分钟空闲超时（覆盖推理慢首 token 与网络自动重连期，收到工具/思考/正文/状态通知均续期）。
# 两者在插件设置或 executor_spec 中调为 0 可关闭对应限制。
DEFAULT_TIMEOUT_MINUTES = 25.0
DEFAULT_IDLE_TIMEOUT_MINUTES = 15.0
PERMISSION_POLICIES = ("reject", "allow", "cancel")


def _minutes(value, default):
    if value is None or str(value).strip() == "":
        return float(default)
    try:
        num = float(value)
    except (TypeError, ValueError):
        return float(default)
    if not math.isfinite(num) or num < 0:
        return float(default)
    return float(num)


def _permission_policy(value):
    policy = str(value or "reject").strip().lower()
    return policy if policy in PERMISSION_POLICIES else "reject"


class Connection:
    def __init__(
        self,
        process,
        cancelled,
        permission_policy="reject",
        on_tool=None,
        on_activity=None,
    ):
        self.process = process
        self.cancelled = cancelled
        self.permission_policy = _permission_policy(permission_policy)
        self.on_tool = on_tool
        self.on_activity = on_activity
        self.serial = 0
        self.session = ""
        self.chunks = []
        self.last_activity = time.monotonic()
        self.last_note = "已建立会话"
        self.started_tool_ids = set()
        self.ended_tool_ids = set()
        self.tool_titles = {}
        self.permission_count = 0

    async def send(self, **frame):
        payload = json.dumps({"jsonrpc": "2.0", **frame}, ensure_ascii=False).encode("utf-8") + b"\n"
        self.process.stdin.write(payload)
        await self.process.stdin.drain()

    def touch(self, note=None):
        self.last_activity = time.monotonic()
        if note:
            self.last_note = note

    @property
    def tool_count(self):
        return len(self.started_tool_ids)

    async def cancel_session(self):
        if self.session:
            try:
                await self.send(method="session/cancel", params={"sessionId": self.session})
            except Exception:
                pass

    def abort_detail(self):
        text = "".join(self.chunks).strip()
        tail = (
            f"中断前助手输出末尾：{text[-500:]}"
            if text
            else "（尚未输出总结文本；外部助手已写入磁盘的文件可先在工作目录查看。）"
        )
        return f"截至中止共发起 {self.tool_count} 次工具调用、本次权限询问 {self.permission_count} 次。{tail}"

    def timeout_message(self, kind, limit_secs, idle_secs, total_secs):
        if limit_secs >= 60 and limit_secs % 60 == 0:
            limit_text = f"{int(limit_secs) // 60} 分钟"
        elif limit_secs >= 1:
            limit_text = f"{limit_secs:.0f} 秒"
        else:
            limit_text = f"{limit_secs:.2f} 秒"
        duration_text = (
            f"持续 {idle_secs:.1f} 秒无外部响应"
            if kind == "空闲超时"
            else f"累计运行 {int(total_secs // 60)} 分 {total_secs % 60:.1f} 秒"
        )
        return f"ACP {kind}（阈值 {limit_text}）：{duration_text}，最后进展「{self.last_note}」。\n{self.abort_detail()}"

    async def request(self, method, idle_timeout=0, max_timeout=0, **params):
        self.serial += 1
        req_id = self.serial
        await self.send(id=req_id, method=method, params=params)
        started = time.monotonic()
        self.touch(f"正在请求 {method}")

        while True:
            now = time.monotonic()
            idle_secs = now - self.last_activity
            total_secs = now - started

            if self.cancelled():
                await self.cancel_session()
                raise RuntimeError(f"ACP 任务已取消。\n{self.abort_detail()}")
            if idle_timeout and idle_secs > idle_timeout:
                await self.cancel_session()
                raise RuntimeError(self.timeout_message("空闲超时", idle_timeout, idle_secs, total_secs))
            if max_timeout and total_secs > max_timeout:
                await self.cancel_session()
                raise RuntimeError(self.timeout_message("总时长到达上限", max_timeout, idle_secs, total_secs))

            try:
                line = await asyncio.wait_for(self.process.stdout.readline(), 0.5)
            except TimeoutError:
                self._emit_activity(None)
                continue
            if not line:
                if self.cancelled():
                    raise RuntimeError("ACP 任务已取消")
                raise RuntimeError(
                    f"ACP 进程在 {method} 期间关闭了标准输出（已运行 {int(total_secs)} 秒）。"
                    f"请检查程序路径、版本、Codex 登录状态与网络。{self.abort_detail()}"
                )

            try:
                frame = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise ValueError(f"外部程序输出非 JSON 帧：{line[:80]!r}") from exc
            if not isinstance(frame, dict) or frame.get("jsonrpc") != "2.0":
                raise ValueError("外部程序未输出有效的 JSON-RPC 2.0 帧")

            incoming = frame.get("method")
            if incoming == "session/request_permission" and "id" in frame:
                await self._answer_permission(frame["id"], frame.get("params") or {})
                continue
            if incoming and "id" in frame:
                await self.send(id=frame["id"], error={"code": -32601, "message": "Unsupported client method"})
                continue
            if incoming:
                self.handle_notification(incoming, frame.get("params") or {})
                continue

            if frame.get("id") == req_id:
                if "error" in frame:
                    error = frame.get("error") or {}
                    if error.get("code") == -32000:
                        raise RuntimeError(
                            "ACP 需要登录。请完成 Codex 认证（内置适配器可使用系统 codex login 复用 ChatGPT 登录状态）。"
                        )
                    raise RuntimeError(f"ACP {method}: {error.get('message', '协议错误')}")
                return frame.get("result") or {}

    def _emit_activity(self, note):
        if self.on_activity:
            self.on_activity(note)

    def handle_notification(self, method, params):
        if method != "session/update":
            return
        session_id = params.get("sessionId")
        if self.session and session_id and session_id != self.session:
            return
        update = params.get("update") or {}
        kind = str(update.get("sessionUpdate") or "")

        if kind == "agent_message_chunk":
            content = update.get("content")
            if isinstance(content, dict) and content.get("type", "text") == "text":
                text = str(content.get("text") or "")
                if text:
                    self.chunks.append(text)
                    compact = " ".join(text.split())[-40:]
                    if compact:
                        self.touch(f"输出：{compact}")
                    else:
                        self.touch()
            return

        if kind in ("tool_call", "tool_call_update"):
            self._handle_tool(update)
            return

        self.touch()
        if kind == "agent_thought_chunk":
            self.touch("模型正在思考推理…")
        elif kind == "session_info_update":
            meta = update.get("_meta") if isinstance(update.get("_meta"), dict) else {}
            codex = meta.get("codex") if isinstance(meta, dict) else None
            err = codex.get("error") if isinstance(codex, dict) else None
            if isinstance(err, dict):
                msg = str(err.get("message") or err.get("additionalDetails") or "").strip()
                if msg and "Reconnecting" in msg:
                    self.touch(f"模型连接重连中（{msg[:40]}）")
                    self._emit_activity(f"外部模型网络重连提示：{msg[:80]}")
        elif kind == "plan":
            entries = update.get("entries") or []
            current = next(
                (e for e in entries if isinstance(e, dict) and e.get("status") == "in_progress"),
                None,
            )
            if current and current.get("content"):
                self.touch(f"计划步骤：{str(current['content'])[:60]}")

    def _handle_tool(self, update):
        tool_id = str(update.get("toolCallId") or "").strip()
        raw_input = update.get("rawInput")
        title = str(update.get("title") or update.get("name") or "").strip()
        kind_hint = str(update.get("kind") or "").strip()
        status = str(update.get("status") or "").lower()
        args = self._normalize_args(raw_input, update)

        if not tool_id:
            self.touch()
            return

        if tool_id not in self.started_tool_ids and tool_id not in self.ended_tool_ids:
            shown = title or kind_hint or "外部工具"
            self.started_tool_ids.add(tool_id)
            self.tool_titles[tool_id] = shown
            self.touch(f"调用工具：{self._summarize(shown, raw_input)}")
            if self.on_tool:
                self.on_tool("start", tool_id, shown, args=args)
        else:
            display = title or self.tool_titles.get(tool_id) or "外部工具"
            self.touch(f"执行工具：{self._summarize(display, raw_input)}")

        if status in ("completed", "failed", "cancelled", "rejected") and tool_id not in self.ended_tool_ids:
            self.ended_tool_ids.add(tool_id)
            label = title or self.tool_titles.get(tool_id) or "外部工具"
            result_text, ok = self._extract_tool_result(update, status)
            self.touch(f"工具{'完成' if ok else '未通过'}：{label}")
            if self.on_tool:
                self.on_tool("end", tool_id, label, result_text=result_text, ok=ok)

    async def _answer_permission(self, msg_id, params):
        """按权限策略应答。

        ACP 协议中 outcome.cancelled 表示“取消当前整个 prompt 回合”，而非拒绝本次授权。
        仅拒绝本次应选 reject 选项并回 outcome.selected，Codex 会改用沙箱内方案继续工作。
        """
        self.permission_count += 1
        options = params.get("options") or []
        tc = params.get("toolCall") or {}
        title = str(tc.get("title") or tc.get("name") or "权限请求")

        def find(prefix):
            for opt in options:
                if isinstance(opt, dict) and str(opt.get("kind") or "") == prefix and opt.get("optionId"):
                    return opt
            for opt in options:
                if isinstance(opt, dict) and str(opt.get("kind") or "").startswith(prefix) and opt.get("optionId"):
                    return opt
            return None

        policy = self.permission_policy
        allow = find("allow_once") or find("allow")
        reject = find("reject_once") or find("reject")
        selected_id = None
        decision_note = ""

        if policy == "allow" and allow is not None:
            selected_id = allow["optionId"]
            decision_note = "自动批准（策略 allow）"
        elif reject is not None and policy in ("reject", "allow"):
            selected_id = reject["optionId"]
            decision_note = "拒绝本次权限，保持外部回合继续运行"

        self.touch(f"权限请求：{title[:30]} → {decision_note or '取消当前回合'}")
        self._emit_activity(f"外部权限请求「{title[:70]}」：{decision_note or '取消当前外部回合（策略=cancel 或无 reject 选项）'}")

        if selected_id is not None:
            await self.send(
                id=msg_id,
                result={"outcome": {"outcome": "selected", "optionId": selected_id}},
            )
        else:
            await self.send(id=msg_id, result={"outcome": {"outcome": "cancelled"}})

    @staticmethod
    def _normalize_args(raw_input, update):
        if isinstance(raw_input, dict):
            return raw_input
        if isinstance(raw_input, str) and raw_input:
            try:
                obj = json.loads(raw_input)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                pass
            return {"input": raw_input[:2000]}
        content = update.get("content")
        if isinstance(content, list):
            for item in content[:2]:
                if isinstance(item, dict):
                    inner = item.get("content") or {}
                    if isinstance(inner, dict) and isinstance(inner.get("text"), str):
                        return {"input": str(inner["text"])[:2000]}
        return {}

    @staticmethod
    def _summarize(title, raw_input, limit=80):
        detail = ""
        if isinstance(raw_input, dict):
            for key in ("cmd", "command", "path", "filePath", "query"):
                if raw_input.get(key):
                    detail = str(raw_input[key]).strip()
                    break
        elif isinstance(raw_input, str):
            detail = raw_input.strip()
        out = f"{title} {detail}".strip() if detail and detail not in title else title
        out = " ".join(out.split())
        return out if len(out) <= limit else out[: limit - 1] + "…"

    @staticmethod
    def _extract_tool_result(update, status):
        texts = []
        content = update.get("content")
        if isinstance(content, list):
            for item in content:
                if not isinstance(item, dict):
                    continue
                item_type = item.get("type")
                if item_type == "content":
                    inner = item.get("content") or {}
                    txt = inner.get("text") if isinstance(inner, dict) else None
                    if txt:
                        texts.append(str(txt))
                elif item_type == "diff":
                    texts.append(f"修改文件 {item.get('path', '')}".strip())
                elif item_type == "terminal":
                    texts.append(f"终端任务 {item.get('terminalId', '')}".strip())
        raw_out = update.get("rawOutput")
        if not texts and raw_out is not None:
            texts.append(raw_out if isinstance(raw_out, str) else json.dumps(raw_out, ensure_ascii=False))

        meta = update.get("_meta") if isinstance(update.get("_meta"), dict) else {}
        term = meta.get("terminal") if isinstance(meta, dict) else {}
        exit_code = term.get("exit_code") if isinstance(term, dict) else None
        ok = status not in ("failed", "cancelled", "rejected") and exit_code in (None, 0)
        body = "\n".join(t for t in texts if t).strip() or f"状态：{status or 'completed'}"
        return body[:6000], ok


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
    """把宿主外部子代理接口桥接到 ACP v1 stdio 进程。"""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        spec = self.executor_spec or {}
        demo = spec.get("demo") is True
        read = (
            None
            if demo
            else caps_for("plugin.config.read", plugin="codex-acp", surface="ui")
        )
        try:
            config = (read() or {}) if read else {}
        except Exception:
            config = {}
        self.argv = launch_args(demo, config)
        self.timeout_max_secs = _minutes(
            spec.get("timeout_minutes", config.get("timeout_minutes")),
            DEFAULT_TIMEOUT_MINUTES,
        ) * 60.0
        self.timeout_idle_secs = _minutes(
            spec.get("idle_timeout_minutes", config.get("idle_timeout_minutes")),
            DEFAULT_IDLE_TIMEOUT_MINUTES,
        ) * 60.0
        self.permission_policy = _permission_policy(
            spec.get("permission_policy") or config.get("permission_policy")
        )
        self.permission_mode = str(
            spec.get("permission_mode") or config.get("permission_mode") or ""
        ).strip()
        self._started_tool_keys = set()

    def execute_turn(self, messages, model):
        return asyncio.run(self.exchange(messages, model))

    def _on_tool_callback(self, action, tool_id, title, args=None, result_text="", ok=True):
        self._last_activity_time = time.time()
        label = str(title or "外部工具")
        key = str(tool_id or label)

        if action == "start":
            payload = dict(args) if isinstance(args, dict) else {}
            if key not in self._started_tool_keys:
                self._started_tool_keys.add(key)
                self._tool_call_count += 1
                ev = getattr(self, "tool_call_started", None)
                if ev is not None:
                    try:
                        ev.emit(self.task_id, label, payload)
                    except Exception:
                        pass
                if hasattr(self, "_add_log"):
                    try:
                        self._add_log("tool_call", label, {"args": payload})
                    except Exception:
                        pass
        elif action == "end":
            text = str(result_text or "")
            ev = getattr(self, "tool_result_received", None)
            if ev is not None:
                try:
                    ev.emit(self.task_id, label, text, bool(ok))
                except Exception:
                    pass
            if hasattr(self, "_add_log"):
                try:
                    self._add_log("tool_result", label, {"result": text, "success": bool(ok)})
                except Exception:
                    pass

    def _on_activity_callback(self, note):
        # 仅刷新存活时间，不发 progress_updated，避免管理器 on_progress 把它当成内部迭代噪声。
        self._last_activity_time = time.time()
        del note

    async def _tracked_request(self, connection, method, idle_timeout=0, max_timeout=0, **params):
        req = asyncio.create_task(
            connection.request(method, idle_timeout=idle_timeout, max_timeout=max_timeout, **params)
        )
        try:
            while not req.done():
                done, _ = await asyncio.wait({req}, timeout=5.0)
                if done:
                    break
                self._last_activity_time = time.time()
            return req.result()
        finally:
            if not req.done():
                req.cancel()
                try:
                    await req
                except BaseException:
                    pass

    async def exchange(self, messages, model):
        cwd = str(Path(getattr(self, "thread_cwd", "") or os.getcwd()).resolve())
        process = await asyncio.create_subprocess_exec(
            *self.argv,
            cwd=cwd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=8 * 1024 * 1024,
        )
        connection = Connection(
            process,
            lambda: self.cancelled,
            permission_policy=self.permission_policy,
            on_tool=self._on_tool_callback,
            on_activity=self._on_activity_callback,
        )
        start_time = time.monotonic()
        handshake_idle = self.timeout_idle_secs if 0 < self.timeout_idle_secs < 120 else 120.0
        try:
            hello = await self._tracked_request(
                connection,
                "initialize",
                protocolVersion=1,
                clientCapabilities={},
                clientInfo={"name": "drifox-codex-acp", "version": "0.2.3"},
                idle_timeout=handshake_idle,
            )
            if hello.get("protocolVersion") != 1:
                raise ValueError("外部程序不支持 ACP v1")
            session = await self._tracked_request(
                connection,
                "session/new",
                cwd=cwd,
                mcpServers=[],
                idle_timeout=handshake_idle,
                max_timeout=self.timeout_max_secs,
            )
            connection.session = str(session["sessionId"])

            if self.permission_mode and self.permission_mode.lower() != "default":
                try:
                    await self._tracked_request(
                        connection,
                        "session/set_mode",
                        sessionId=connection.session,
                        modeId=self.permission_mode,
                        idle_timeout=15.0,
                        max_timeout=self.timeout_max_secs,
                    )
                except Exception as exc:
                    raise RuntimeError(
                        f"Codex 不支持权限模式 {self.permission_mode!r}（可选 read-only / workspace-write / agent / agent-full-access，或留空用服务默认）：{exc}"
                    ) from exc

            if model:
                await self._apply_model(connection, session, model)

            blocks = []
            for message in messages:
                content = message.get("content", "")
                if not isinstance(content, str):
                    content = json.dumps(content, ensure_ascii=False)
                role = str(message.get("role") or "user")
                blocks.append({"type": "text", "text": f"[{role}]\n{content}"})
            hint = (
                "\n【宿主运行提示】访问外网或改动当前工作目录以外文件的权限请求可能按宿主策略被拒绝，"
                "若被拒请继续使用当前工作目录内的离线/本地依赖完成目标并落盘交付。"
            )
            if blocks:
                blocks[-1]["text"] += hint
            else:
                blocks.append({"type": "text", "text": hint.strip()})

            reply = await self._tracked_request(
                connection,
                "session/prompt",
                sessionId=connection.session,
                prompt=blocks,
                idle_timeout=self.timeout_idle_secs,
                max_timeout=self.timeout_max_secs,
            )
            usage = reply.get("usage") or {}
            if isinstance(usage, dict) and (usage.get("inputTokens") or usage.get("outputTokens")):
                ev = getattr(self, "token_usage_updated", None)
                inp = int(usage.get("inputTokens") or 0)
                outp = int(usage.get("outputTokens") or 0)
                tot = int(usage.get("totalTokens") or (inp + outp))
                if ev is not None:
                    try:
                        ev.emit(self.task_id, inp, outp, tot)
                    except Exception:
                        pass

            stop_reason = str(reply.get("stopReason") or "")
            if stop_reason != "end_turn":
                elapsed = int(time.monotonic() - start_time)
                raise RuntimeError(
                    f"ACP 回合提前结束（stopReason={stop_reason}，耗时 {elapsed // 60} 分 {elapsed % 60} 秒）。\n"
                    f"{connection.abort_detail()}"
                )
            result = "".join(connection.chunks).strip()
            if not result:
                raise RuntimeError(
                    f"外部助手返回 end_turn 但未输出文本总结（耗时 {int(time.monotonic() - start_time)} 秒，"
                    f"执行工具调用 {self._tool_call_count} 次）。"
                )
            return result
        finally:
            try:
                process.stdin.close()
            except Exception:
                pass
            try:
                await asyncio.wait_for(process.wait(), 3)
            except TimeoutError:
                if process.returncode is None:
                    process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), 3)
                except TimeoutError:
                    if process.returncode is None:
                        process.kill()
                        await process.wait()

    @staticmethod
    async def _apply_model(connection, session, model):
        option = next(
            (
                item
                for item in session.get("configOptions") or []
                if isinstance(item, dict) and (item.get("category") == "model" or item.get("id") == "model")
            ),
            None,
        )
        try:
            if option:
                await connection.request(
                    "session/set_config_option",
                    sessionId=connection.session,
                    configId=option["id"],
                    value=model,
                    idle_timeout=15.0,
                )
            elif session.get("models"):
                await connection.request(
                    "session/set_model",
                    sessionId=connection.session,
                    modelId=model,
                    idle_timeout=15.0,
                )
            else:
                raise ValueError("ACP 服务未提供模型选择，请留空模型使用服务默认值")
        except RuntimeError as exc:
            raise RuntimeError(
                f"ACP 模型 {model!r} 设置失败：{exc}。请核对模型 ID，或留空模型使用默认模型。"
            ) from exc


def register_ui(registry):
    registry.register_subagent_executor("codex-acp", "codex-acp", StdioExecutor)
