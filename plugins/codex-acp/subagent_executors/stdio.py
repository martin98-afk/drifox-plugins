"""ACP v1 客户端。外部程序、协议协商、权限策略、超时预算与进度透传由插件管理。"""

import asyncio
import hashlib
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from drifox_zero.sdk import ExternalSubAgentExecutor, caps_for

ROOT = Path(__file__).resolve().parents[1]


def _load_harness():
    # 运行时入口是独立模块。每次重载绑定本插件目录的助手发现逻辑，不污染全局导入路径。
    spec = importlib.util.spec_from_file_location(f"{__name__}.harness", ROOT / "harness.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


harness = _load_harness()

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
        provider="codex",
    ):
        self.provider = provider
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
                    f"请检查程序版本。{harness.login_tip(self.provider)}。{self.abort_detail()}"
                )

            if not line.strip():
                continue
            try:
                frame = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise ValueError(f"ACP {method} 收到非 JSON 内容，请让程序把日志写到 stderr") from exc
            if not isinstance(frame, dict) or frame.get("jsonrpc") != "2.0":
                raise ValueError(f"ACP {method} 未收到有效的 JSON-RPC 2.0 帧")

            incoming = frame.get("method")
            if incoming == "session/request_permission" and "id" in frame:
                request = frame.get("params")
                if not self.session or not isinstance(request, dict) or request.get("sessionId") != self.session:
                    await self.send(id=frame["id"], result={"outcome": {"outcome": "cancelled"}})
                else:
                    await self._answer_permission(frame["id"], request)
                continue
            if incoming and "id" in frame:
                await self.send(id=frame["id"], error={"code": -32601, "message": "Unsupported client method"})
                continue
            if incoming:
                self.handle_notification(incoming, frame.get("params") or {})
                continue

            if type(frame.get("id")) is int and frame["id"] == req_id:
                if "error" in frame:
                    error = frame["error"]
                    if not isinstance(error, dict):
                        raise ValueError(f"ACP {method} 错误响应格式无效")
                    if error.get("code") == -32000:
                        raise RuntimeError(
                            f"{harness.title(self.provider)} 需要登录。{harness.login_tip(self.provider)}。"
                        )
                    raise RuntimeError(f"ACP {method}: {error.get('message', '协议错误')}")
                if not isinstance(frame.get("result"), dict):
                    raise ValueError(f"ACP {method} 未返回结果对象")
                return frame["result"]

    def _emit_activity(self, note):
        if self.on_activity:
            self.on_activity(note)

    def handle_notification(self, method, params):
        if method != "session/update" or not isinstance(params, dict):
            return
        session_id = params.get("sessionId")
        if not self.session or session_id != self.session:
            return
        update = params.get("update")
        if not isinstance(update, dict):
            return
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


PLUGIN_NAME = "codex-acp"
ACP_ENTRY_REL = Path("@agentclientprotocol/codex-acp/dist/index.js")
CODEX_NPM_PKG = "@openai/codex@0.172.0"


def _data_root():
    """获取宿主插件持久数据根目录（优先走 storage.data_dir 能力，离线/测试时回落用户目录）。"""
    try:
        reader = caps_for("storage.data_dir", plugin=PLUGIN_NAME, surface="tool")
        val = reader() if callable(reader) else ""
        if val:
            return Path(str(val)).expanduser().resolve()
    except Exception:
        pass
    return Path.home() / ".drifox"


def plugin_data_dir():
    return _data_root() / "plugin_data" / PLUGIN_NAME


def find_node_binary():
    """使用 node-runtime 注入 PATH（或系统已装）的 node；本插件不再随包重复带 node。"""
    found = harness.locate("node")
    if found and Path(found).is_file():
        return str(found)
    raise RuntimeError("未在 PATH 中找到 Node.js。请点击安装首个依赖插件「node-runtime」并确保它已启用。")


def _npm_executable():
    npm = harness.locate("npm")
    if npm:
        return npm
    raise RuntimeError("未在 PATH 中找到 npm 可执行文件（请确认 node-runtime 已启用或系统已安装 Node.js）。")


def _npm_runner_argv(extra_args):
    """构建可直接 CreateProcess 运行 npm 的 argv（同时处理 Windows 的 npm.cmd shell 包装）。"""
    npm = _npm_executable()
    node = harness.locate("node")
    if os.name == "nt" and node and npm.lower().endswith(".cmd"):
        node_dir = Path(node).resolve().parent
        npm_cli = node_dir / "node_modules" / "npm" / "bin" / "npm-cli.js"
        root_cli = Path(npm).resolve().parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
        for cand in (npm_cli, root_cli):
            if cand.is_file():
                return [node, str(cand), *extra_args]
        raise RuntimeError("未找到 npm-cli.js，请修复 Node.js 安装")
    return [npm, *extra_args]


def _run_npm_sync(node_bin, args, cwd, timeout=900):
    env = os.environ.copy()
    env["PATH"] = str(Path(node_bin).parent) + os.pathsep + env.get("PATH", "")
    argv = _npm_runner_argv([str(a) for a in args])
    return subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, timeout=timeout)


_install_lock = threading.Lock()


def _adapter_cache():
    # 依赖升级与正在执行的任务互不干扰。只在源码安装缺少打包适配器时使用。
    digest = hashlib.sha256((ROOT / "adapter/package-lock.json").read_bytes()).hexdigest()[:16]
    return plugin_data_dir() / "adapters" / digest


def _existing_acp_entry(relative):
    deps = ROOT / "deps"
    for folder in (deps / sys.platform, deps):
        bundled = folder / "adapter/node_modules" / relative
        if bundled.is_file():
            return bundled
    cached = _adapter_cache() / "node_modules" / relative
    return cached if cached.is_file() else None


def ensure_acp_entry(node_bin, relative=ACP_ENTRY_REL):
    """源码安装首次准备依赖，完整校验后原子发布，避免并发任务读到半成品。"""
    entry = _existing_acp_entry(relative)
    if entry is not None:
        return entry
    with _install_lock:
        entry = _existing_acp_entry(relative)
        if entry is not None:
            return entry
        target = _adapter_cache()
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as temp:
            staging = Path(temp)
            for fname in ("package.json", "package-lock.json"):
                shutil.copy2(ROOT / "adapter" / fname, staging / fname)
            result = _run_npm_sync(
                node_bin,
                [
                    "ci", "--omit=dev", "--omit=optional", "--omit=peer", "--ignore-scripts",
                    "--no-bin-links", "--no-audit", "--no-fund",
                ],
                cwd=staging,
                timeout=600,
            )
            if result.returncode != 0:
                raise RuntimeError(
                    "自动安装 ACP 适配器依赖失败：\n" + (result.stderr or b"").decode("utf-8", errors="replace")[-800:]
                )
            for spec in harness.HARNESS.values():
                if spec.adapter and not (
                    staging / "node_modules/@agentclientprotocol" / spec.adapter / "dist/index.js"
                ).is_file():
                    raise FileNotFoundError(f"适配器安装完成后入口缺失：{spec.adapter}")
            try:
                staging.rename(target)
            except OSError:
                # 另一个进程或刚热重载的插件可能已先完成安装。
                if not (target / "node_modules" / relative).is_file():
                    raise
        return target / "node_modules" / relative


def resolve_codex_binary(config, node_bin):
    """定位要交给 codex-acp 的 CODEX_PATH：显式配置 > 机器 PATH 中已有的 codex > 持久缓存 > 首次自动安装一次。"""
    custom = str(config.get("codex_path") or "").strip()
    if custom:
        hit = harness.locate(custom)
        if not hit:
            raise ValueError(f"配置的 Codex 路径不存在或不可执行：{custom}")
        return str(hit)

    system_codex = harness.locate("codex")
    if system_codex:
        return system_codex

    cache_dir = plugin_data_dir() / "codex-cli"
    # npm --install-strategy=hoisted 与普通 install 均在 node_modules/.bin 下生成跨平台可执行壳（win .cmd / unix 脚本）
    bin_name = "codex.cmd" if os.name == "nt" else "codex"
    cached_bin = cache_dir / "node_modules" / ".bin" / bin_name
    if cached_bin.is_file():
        return str(cached_bin)

    # 首次自动拉取一次到插件持久缓存目录（升级插件包也不丢）
    cache_dir.mkdir(parents=True, exist_ok=True)
    version = str(config.get("codex_version") or "").strip()
    if version and not all(piece.isascii() and piece.isdecimal() for piece in version.split(".")):
        raise ValueError("Codex 版本需为数字版本号，例如 0.172.0")
    pkg_spec = f"@openai/codex@{version}" if version else CODEX_NPM_PKG
    # 明确保存到缓存目录：生成最小 package.json
    pkg_json_path = cache_dir / "package.json"
    if not pkg_json_path.is_file():
        pkg_json_path.write_text(
            json.dumps({"name": "codex-acp-codex-cache", "private": True}, indent=2),
            encoding="utf-8",
        )
    result = _run_npm_sync(
        node_bin,
        ["install", "--prefix", str(cache_dir), "--include=optional", "--ignore-scripts", pkg_spec, "--no-audit", "--no-fund", "--loglevel=error"],
        cwd=cache_dir,
        timeout=1200,
    )
    if result.returncode != 0 or not cached_bin.is_file():
        raise RuntimeError(
            f"首次拉取 Codex CLI（{pkg_spec}）失败。可在设置中指定本机已装好的 codex 路径（codex_path），或手动执行 npm install -g @openai/codex。\n"
            + (result.stderr or b"").decode("utf-8", errors="replace")[-1000:]
        )
    return str(cached_bin)


def _available():
    cache = plugin_data_dir() / "codex-cli/node_modules/.bin" / ("codex.cmd" if os.name == "nt" else "codex")
    return harness.discover(cache)


def _launch(key, config, available, *, check=False):
    """检查只使用已经安装的程序，配置错误时绝不向其他助手转发历史。"""
    env = {"PATH": os.pathsep.join(map(str, harness.search_dirs()))}
    if key == "custom":
        command = str(config.get("command") or "").strip()
        exe = harness.locate(command) if command else None
        if not exe:
            raise ValueError("请在高级设置中填写可执行的 ACP 程序路径，启动参数可留空")
        return [exe, *harness.parse_args(config.get("args"))], env

    spec = harness.HARNESS[key]
    binary = available.get(key)
    extra = harness.parse_args(config.get("args")) if key == "codex" and not config.get("command") else []
    explicit = str(config.get("codex_path") or "").strip() if key == "codex" else ""
    if explicit:
        binary = harness.locate(explicit)
        if not binary:
            raise ValueError("配置的 Codex 路径无效，请更正或清空后使用自动发现")
    if not binary and (key != "codex" or check):
        hint = "。若已装过，请检查本机 claude --version 能否正常运行" if key == "claude" else ""
        raise ValueError(f"未找到 {spec.title}，请先安装并登录 {spec.command}，或在设置中选择其他助手{hint}")
    if not spec.adapter:
        return [binary, *spec.args], env
    if binary and not explicit and Path(binary).stem.lower() == spec.adapter:
        return [binary, *extra], env

    node = find_node_binary()
    relative = Path("@agentclientprotocol") / spec.adapter / "dist/index.js"
    entry = _existing_acp_entry(relative) if check else ensure_acp_entry(node, relative)
    if entry is None:
        raise ValueError(f"本机已发现 {spec.title}，请安装带适配器的完整市场包再自检")
    if key == "codex":
        env["CODEX_PATH"] = binary or resolve_codex_binary(config, node)
    else:
        env["CLAUDE_CODE_EXECUTABLE"] = binary
    return [node, str(entry), *extra], env


def build_launch(config):
    available = _available()
    key = harness.choose(config, {}, available)
    return _launch(key, config, available)


def launch_args(demo, config):
    if demo:
        return [find_node_binary(), str(ROOT / "demo.mjs")]
    return build_launch(config)[0]


class StdioExecutor(ExternalSubAgentExecutor):
    """把宿主外部子代理接口桥接到 ACP v1 stdio 进程。"""

    id = PLUGIN_NAME

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        spec = self.executor_spec or {}
        self.demo = spec.get("demo") is True
        self.check_only = spec.get("check_only") is True
        read = None if self.demo else caps_for("plugin.config.read", plugin=PLUGIN_NAME, surface="tool")
        config = (read() or {}) if read else {}
        self.config = config
        self.provider = ""
        self.argv = []
        self.extra_env = {}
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
        # 文件探测和首次准备依赖只在工作线程内执行，构造执行器时不阻塞桌面。
        if self.cancelled:
            raise RuntimeError("ACP 任务已取消")
        if not self.argv:
            if self.demo:
                self.provider = "demo"
                self.argv = launch_args(True, {})
            else:
                available = _available()
                self.provider = harness.select_for_task(
                    self.config, self.executor_spec, available, getattr(self, "task_description", "")
                )
                self.detected = [harness.title(key) for key in available]
                self.argv, self.extra_env = _launch(self.provider, self.config, available, check=self.check_only)
                # 已保存的 Codex 沙箱模式与自动批准设置不自动继承给其他供应商。
                if self.provider != "codex":
                    self.permission_mode = ""
                    self.permission_policy = "reject"
                self._add_log("info", f"本地 ACP 助手 · {harness.title(self.provider)}")
        if self.cancelled:
            raise RuntimeError("ACP 任务已取消")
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
        proc_env = os.environ.copy()
        if self.extra_env:
            proc_env.update(self.extra_env)
        process = await asyncio.create_subprocess_exec(
            *self.argv,
            cwd=cwd,
            env=proc_env,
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
            provider=self.provider,
        )
        start_time = time.monotonic()
        handshake_idle = min(self.timeout_idle_secs or 120, 15 if self.check_only else 120)
        try:
            hello = await self._tracked_request(
                connection,
                "initialize",
                protocolVersion=1,
                clientCapabilities={},
                clientInfo={"name": "drifox-local-acp", "version": "0.3.4"},
                idle_timeout=handshake_idle,
                max_timeout=handshake_idle,
            )
            if type(hello.get("protocolVersion")) is not int or hello["protocolVersion"] != 1:
                raise ValueError("外部程序不支持 ACP v1")
            if self.check_only:
                detected = "、".join(self.detected) or "无预设程序"
                return (
                    f"检测到 {detected}。{harness.title(self.provider)} 已通过 ACP v1 握手。"
                    "本次未发送会话内容，未验证登录和模型额度。"
                )
            session = await self._tracked_request(
                connection,
                "session/new",
                cwd=cwd,
                mcpServers=[],
                idle_timeout=handshake_idle,
                max_timeout=self.timeout_max_secs,
            )
            if not isinstance(session.get("sessionId"), str) or not session["sessionId"].strip():
                raise ValueError("ACP session/new 未返回有效会话编号")
            connection.session = session["sessionId"]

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


def register(pool):
    pool["runtime.executor.register"](StdioExecutor)
