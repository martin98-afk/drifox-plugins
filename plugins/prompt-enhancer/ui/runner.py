# -*- coding: utf-8 -*-
"""工坊 LLM 执行器：支持单角度立即优化、多选合成、多步串行、平行对比试跑。

硬性原则：
- 优化任务由 task.background 调度，任务内部管理并行与超时，UI 主线程只消费 Qt 信号（QueuedConnection）；
- 真取消通过 EngineSession.cancel() 主动中断正跑中的 turn，然后 cleanup()，绝不假装取消；
- 强制指定超时与输出 token 上限（「最大输出」键，非「最大Token」窗口上下文键，来源旧版实测教训），
  model_config_override 带实际键名防思考模式/长 token 污染系统请求；
- 本模块绝不触碰输入框按钮的 icon / disabled / style，保证「按钮状态不变」需求。
"""
from __future__ import annotations

import re
import threading
from typing import Any, Callable, Dict, List, Optional

from loguru import logger
from PyQt5.QtCore import QObject, pyqtSignal

from .core import compose_system_prompt

TURN_TIMEOUT = 150.0
RUNNER_TIMEOUT_GRACE = 30.0

# 防思考标签与代码围栏外裹渗漏到提示词正文
_CODE_FENCE_FULL_RE = re.compile(r"\A```[\w-]*\s*\n(?P<body>.*?)\n```\s*\Z", re.DOTALL)
_THINK_RE = re.compile(r"<think>.*?(?:</think>|\Z)", re.DOTALL)
_PREFIX_CHAT_RE = re.compile(r"^(?:好的[，,]?\s*以下是|以下是为优化|优化后的提示词如下)[：:，,\s]*", re.MULTILINE)


def clean_model_output(text: str) -> str:
    if not text:
        return ""
    s = str(text).strip()
    # 先剥离 thought
    s = _THINK_RE.sub("", s).strip()
    # 只剥最外圈围栏（内部原本有 ``` 的不要误吞）
    m = _CODE_FENCE_FULL_RE.match(s)
    if m:
        s = m.group("body").strip()
    return s


class JobController(QObject):
    """一个工作流会话控制器：支持顺序链、并行多臂；随时 cancel_all()。

    Signals:
        stage_progress(stage_label, finished_count, total_count)
        partial_result(slot_key, angle_names_list, text, elapsed_ms)
        finished(results_dict, first_error_str, cancelled_bool, elapsed_ms)
    """

    sig_progress = pyqtSignal(str, int, int)
    sig_partial = pyqtSignal(str, object, str, float)
    sig_finished = pyqtSignal(object, str, bool, float)

    def __init__(self, session_factory: Callable[..., Any], parent: Optional[QObject] = None):
        super().__init__(parent)
        self._session_factory = session_factory
        self.task = None
        self._cancel_event = threading.Event()
        self._lock = threading.Lock()
        self._active_sessions: List[Any] = []
        self._threads: List[threading.Thread] = []

    @property
    def cancelled(self) -> bool:
        return self._cancel_event.is_set() or (self.task is not None and self.task.cancelled())

    def cancel_all(self) -> None:
        self._cancel_event.set()
        with self._lock:
            sessions = list(self._active_sessions)
        for s in sessions:
            try:
                s.cancel()
            except Exception as e:  # noqa: BLE001
                logger.debug(f"[PromptEnhancer] session.cancel 异常: {e}")

    def _call_session(self, system_prompt: str, user_text: str, model_cfg: Dict[str, Any]) -> Dict[str, Any]:
        import time

        t0 = time.monotonic()
        if self.cancelled:
            return {"cancelled": True, "text": "", "error": "", "elapsed_ms": 0}
        session = None
        try:
            session = self._session_factory(model_cfg)
            with self._lock:
                self._active_sessions.append(session)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[PromptEnhancer] 创建引擎会话失败: {e}")
            return {"error": f"{type(e).__name__}: {e}", "text": ""}

        box: Dict[str, Any] = {}
        done = threading.Event()

        def _turn():
            try:
                if self.cancelled:
                    box["cancelled"] = True
                    return
                res = session.turn(
                    system=system_prompt,
                    user=user_text,
                    tools=[],
                    timeout=TURN_TIMEOUT,
                )
                err = getattr(res, "error", None)
                timed_out = bool(getattr(res, "timed_out", False))
                cancelled = bool(getattr(res, "cancelled", False))
                if cancelled or self.cancelled:
                    box["cancelled"] = True
                    box["text"] = _extract_partial_assistant_text(res)
                elif timed_out:
                    partial_txt = _extract_partial_assistant_text(res)
                    box["text"] = partial_txt
                    box["partial"] = bool(partial_txt)
                    if partial_txt:
                        box["error"] = ""
                        box["truncated_notice"] = "生成超时，仅保留了部分结果。"
                    else:
                        box["error"] = f"优化超时（>{int(TURN_TIMEOUT)}s），未产出可用内容，建议重试或换个更快模型。"
                elif err:
                    partial_txt = _extract_partial_assistant_text(res)
                    box["text"] = partial_txt
                    box["partial"] = bool(partial_txt)
                    e_str = str(err)
                    is_trunc = ("截断" in e_str) or ("finish_reason=length" in e_str)
                    if is_trunc and partial_txt:
                        # 截断但已有可用长产物：去除致命 error 把半成品放到右侧视图，横幅给出的友好修复路线
                        box["error"] = ""
                        box["truncated_notice"] = "已达到输出上限，结果不完整。可在工坊设置中提高上限后重试。"
                    else:
                        box["error"] = e_str
                else:
                    # 正常完成：宿主 ChatResult.text 可能因流式聚合差异而空，通过公共兜底函数尝试 messages
                    box["text"] = clean_model_output(getattr(res, "text", "") or "") or _extract_partial_assistant_text(res)
            except Exception as e:  # noqa: BLE001
                if self.cancelled:
                    box["cancelled"] = True
                else:
                    logger.exception("[PromptEnhancer] turn 抛未捕获异常")
                    box["error"] = f"{type(e).__name__}: {e}"
            finally:
                try:
                    session.cleanup()
                except Exception:
                    pass
                done.set()

        t = threading.Thread(target=_turn, daemon=True, name="pe-workshop-turn")
        with self._lock:
            self._threads.append(t)
        t.start()

        deadline = time.monotonic() + TURN_TIMEOUT + RUNNER_TIMEOUT_GRACE
        while not done.wait(0.2):
            if self.cancelled:
                if not self._cancel_event.is_set():
                    self.cancel_all()
                # 让 turn 观察到取消并完成清理，避免早于会话退出就通知界面可重试。
                done.wait(1.0)
                break
            if time.monotonic() >= deadline:
                break
        with self._lock:
            if session in self._active_sessions:
                self._active_sessions.remove(session)
        elapsed = (time.monotonic() - t0) * 1000.0
        if not done.is_set():
            if self.cancelled:
                return {"cancelled": True, "text": "", "error": "", "elapsed_ms": elapsed}
            try:
                session.cancel()
                session.cleanup()
            except Exception:
                pass
            return {"error": f"工程超时保护触发（>{int(TURN_TIMEOUT + RUNNER_TIMEOUT_GRACE)}s 未完成）", "cancelled": False, "elapsed_ms": elapsed}
        box.setdefault("text", "")
        box.setdefault("error", "")
        box["elapsed_ms"] = elapsed
        return box


class _RunSignalBridge(QObject):
    """每条执行线程专用的信号转发桥（由主线程持有，防结果被 GC 截断）。"""

    progress = pyqtSignal(object)
    partial = pyqtSignal(str, object, str, float)
    finished = pyqtSignal(object, str, bool, float)


class WorkshopRun:
    """执行器任务（一次 run 承载一种完整模式）。

    mode:
      - "merge":    把全部选中角度拼进同一个 system prompt 发一次请求，产出 1 份结果槽；
      - "serial":   按勾选顺序依次把上一棒产出喂给下一棒视角的 system prompt，最终只取最后一棒（分步进度实时刷新）；
      - "parallel": 每个选中角度各自独立跑一份 raw draft，结果分别放在 ``slot_{id}`` 里供对照切换。
    """

    def __init__(
        self,
        mode: str,
        angles: List[Dict[str, Any]],
        draft_text: str,
        model_cfg: Dict[str, Any],
        session_factory: Callable[..., Any],
        global_rules: str = "",
        extra_requirement: str = "",
        slots_labels: Optional[Dict[str, List[str]]] = None,
    ):
        super().__init__()
        self.mode = mode if mode in ("merge", "serial", "parallel") else "merge"
        self.angles = list(angles)
        self.draft_text = draft_text
        self.model_cfg = model_cfg
        self.global_rules = global_rules
        self.extra_requirement = extra_requirement
        self.slots_labels = slots_labels or {}
        self.bridge = _RunSignalBridge()
        self.controller = JobController(session_factory)

    def request_cancel(self) -> None:
        self.controller.cancel_all()

    def _run_slots_by_angle(self, draft: str, angle_list: List[Dict[str, Any]]) -> bool:
        """对给定的每个角度并行发起，写进对应 slot id（平行试跑 或 single 模式复用）。"""
        if not angle_list:
            return False
        total = len(angle_list)
        results: Dict[str, Any] = self._results_ref
        first_err = self._error_box
        lock = threading.Lock()
        workers: List[threading.Thread] = []
        done_counter = [0]

        def _one(a: Dict[str, Any]):
            if self.controller.cancelled:
                return
            sys_prompt = compose_system_prompt([a], self.global_rules, self.extra_requirement)
            r = self.controller._call_session(sys_prompt, draft, self.model_cfg)
            with lock:
                done_counter[0] += 1
                self.bridge.progress.emit((f"已完成 {done_counter[0]}/{total} 个方向", done_counter[0], total))
            if r.get("cancelled"):
                return
            if r.get("error"):
                first_err.append(f"{a['name']}：{r['error']}")
            elif not r.get("text"):
                first_err.append(f"{a['name']}：未返回正文")
            else:
                text = r.get("text", "")
                names = [a["name"]]
                self.bridge.partial.emit("slot_" + a["id"], names, text, float(r.get("elapsed_ms") or 0))
                with lock:
                    results["slot_" + a["id"]] = {
                        "angle_names": names, "text": text, "notice": r.get("truncated_notice", "")
                    }

        for a in angle_list:
            th = threading.Thread(target=_one, args=(a,), daemon=True, name="pe-parallel-" + a["id"][:10])
            workers.append(th)
            th.start()
        for th in workers:
            th.join()
        return True

    def run(self, task=None) -> None:
        import time

        self.controller.task = task
        t_start = time.monotonic()
        self.results: Dict[str, Any] = {}
        self._results_ref = self.results
        errors: List[str] = []
        self._error_box = errors
        cancelled = False

        try:
            if not self.angles:
                errors.append("请至少选择一个优化角度")
                return

            first_angle = self.angles[0]["name"]

            if self.mode == "merge" or len(self.angles) == 1:
                if len(self.angles) > 1 and self.mode == "merge":
                    label = "正在合并优化 · " + " + ".join(a["name"] for a in self.angles)
                    sys_prompt = compose_system_prompt(self.angles, self.global_rules, self.extra_requirement)
                    key = "slot_" + self.angles[0]["id"]
                    slot_names = [a["name"] for a in self.angles]
                else:
                    label = f"正在按「{first_angle}」优化…"
                    sys_prompt = compose_system_prompt(self.angles[:1], self.global_rules, self.extra_requirement)
                    key = "slot_" + self.angles[0]["id"]
                    slot_names = [self.angles[0]["name"]]

                self.bridge.progress.emit((label, 0, 1))
                r = self.controller._call_session(sys_prompt, self.draft_text, self.model_cfg)
                if r.get("cancelled"):
                    cancelled = True
                elif r.get("error"):
                    errors.append(str(r["error"]))
                else:
                    text = r.get("text", "")
                    results = {"angle_names": slot_names, "text": text, "notice": r.get("truncated_notice") or ""}
                    self.results[key] = results
                    self.bridge.partial.emit(key, slot_names, text, float(r.get("elapsed_ms") or 0))

            elif self.mode == "serial":
                draft = self.draft_text
                prev_text = ""
                for idx, a in enumerate(self.angles):
                    if self.controller.cancelled:
                        cancelled = True
                        break
                    self.bridge.progress.emit((f"第 {idx + 1}/{len(self.angles)} 步 · {a['name']}", idx, len(self.angles)))
                    # 串行串联：第 1 棒忠于原文；后续棒只在上一棒产物基础上做该角度的精修，并带上原始源以便核对事实
                    sys_prompt = compose_system_prompt([a], self.global_rules, self.extra_requirement)
                    if idx == 0:
                        user_msg = draft
                    else:
                        user_msg = (
                            "请在上一步的改写稿上继续优化，并核对原稿中的事实与约束。\n\n"
                            f"【原稿】\n{self.draft_text}\n\n【上一步改写稿】\n{draft}"
                        )
                    r = self.controller._call_session(sys_prompt, user_msg, self.model_cfg)
                    cancelled = bool(r.get("cancelled"))
                    if cancelled or r.get("error") or not r.get("text"):
                        if not cancelled:
                            errors.append(f"第 {idx + 1} 步（{a['name']}）：{r.get('error') or '未返回正文'}")
                        if prev_text:
                            self.results["slot_" + self.angles[idx - 1]["id"]] = {
                                "angle_names": [x["name"] for x in self.angles[:idx]],
                                "text": prev_text, "notice": f"仅完成前 {idx} 步",
                            }
                        break
                    draft = prev_text = r["text"]
                    # 截断时不要用半篇文字继续下一步。
                    if r.get("truncated_notice") or idx == len(self.angles) - 1:
                        names = [x["name"] for x in self.angles[:idx + 1]]
                        key = "slot_" + a["id"]
                        self.results[key] = {
                            "angle_names": names, "text": draft, "notice": r.get("truncated_notice", "")
                        }
                        self.bridge.partial.emit(key, names, draft, float(r.get("elapsed_ms") or 0))
                        break

            elif self.mode == "parallel":
                self._run_slots_by_angle(self.draft_text, self.angles)
        except Exception as e:  # noqa: BLE001
            logger.exception("[PromptEnhancer] 工坊执行任务顶层异常")
            errors.append(f"{type(e).__name__}: {e}")
        finally:
            elapsed = (time.monotonic() - t_start) * 1000.0
            self.bridge.finished.emit(self.results, "；".join(errors), cancelled or self.controller.cancelled, elapsed)


def _extract_partial_assistant_text(res: Any) -> str:
    """模型流式到达 finish_reason=length 或 error 时，EngineSession 返回的 ChatResult.text 可能为空，
    但已产生的 delta 正文会保留在 `result.messages` 的最后几条 assistant content 中。尽量把该部分文本捞回来用。"""
    direct = (getattr(res, "text", "") or "").strip()
    if direct:
        return clean_model_output(direct)
    msgs = getattr(res, "messages", None) or []
    for m in reversed(msgs):
        if not isinstance(m, dict) or m.get("role") != "assistant":
            continue
        content = m.get("content", "")
        if isinstance(content, list):
            parts = []
            for blk in content:
                if isinstance(blk, dict) and blk.get("type") in ("text",):
                    t = str(blk.get("text") or "").strip()
                    if t:
                        parts.append(t)
            text = "\n".join(parts).strip()
            if text:
                return clean_model_output(text)
        elif isinstance(content, str) and content.strip():
            return clean_model_output(content.strip())
    return ""


def build_enhance_model_config(base_cfg: Optional[Dict[str, Any]], output_tokens: int = 16384) -> Dict[str, Any]:
    """模型采样参数覆盖：最大输出统一提升到 output_tokens（默认 16384，思考模型也能写完推理+正文）
    
    并用平行英文别名 + 口味采样参数确保主程序顶层浅 merge 后不再被会话默认的低 4096 截断；
    思考默认关闭避免思考预算吃掉正文输出 tokens。
    """
    cfg = dict(base_cfg or {})
    # 不轻易覆盖「最大Token」（它是上下文窗口语义），只删残留的英文 max_tokens 防止伪造字段进 extra_body 导致非预期
    try:
        out_cap = max(2048, min(131072, int(output_tokens or 16384)))
    except Exception:
        out_cap = 16384
    for k in ("max_tokens", "max_output_tokens", "最大新Token"):
        cfg.pop(k, None)
    # 保留原窗口「最大输出」特值若比 out_cap 更大？不，增强单次上限由工坊配置决定，限制在合理区间避免烧爆上下文
    cfg.update({"温度": 0.35, "最大输出": out_cap, "思考模式": False})
    return cfg

