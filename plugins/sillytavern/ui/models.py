"""将酒馆的消息交给独立 DriFox 引擎，凭据只在宿主侧使用。"""

from __future__ import annotations

import hashlib
from datetime import datetime
from uuid import uuid4

CURRENT = "drifox-current"


class InvalidRequest(ValueError):
    """可安全向酒馆显示的请求错误。"""


def catalog(providers, enumerate_models):
    choices = [{"id": CURRENT, "label": "跟随 DriFox 当前模型"}]
    routes = {CURRENT: None}
    for provider in providers():
        cid = provider.get("id")
        if not cid or provider.get("capability_type", "chat") != "chat":
            continue
        label = provider.get("display_name") or provider.get("provider_name") or cid
        for model in enumerate_models(cid):
            name = model.get("name")
            if not name or model.get("capability_type", "chat") != "chat":
                continue
            # 同名模型跨服务商独立，网页不持有宿主配置 ID。
            key = "drifox-" + hashlib.blake2s(f"{cid}\0{name}".encode(), digest_size=12).hexdigest()
            if key not in routes:
                routes[key] = (cid, name)
                choices.append({"id": key, "label": f"{label} · {name}"})
    return choices, routes


def parameters(body):
    result = {}
    for key, target, low, high in [
        ("temperature", "温度", 0, 2),
        ("top_p", "top_p", 0, 1),
        ("frequency_penalty", "frequency_penalty", -2, 2),
        ("presence_penalty", "presence_penalty", -2, 2),
    ]:
        value = body.get(key)
        if type(value) in (float, int) and low <= value <= high:
            result[target] = value
    limit = body.get("max_completion_tokens") or body.get("max_tokens")
    if type(limit) is int and limit > 0:
        result["最大输出"] = limit
    return result


def create_turn(body, routes, config, engine):
    """原顺序保留角色、世界书与多轮对话。拒绝网页传入工具和宿主配置。"""
    key = body.get("model")
    if not isinstance(key, str) or key not in routes:
        raise InvalidRequest("模型已不可用，请在 DriFox 模型中重新选择。")
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        raise InvalidRequest("酒馆未发送上下文。")
    clean = []
    for msg in messages:
        if not isinstance(msg, dict) or msg.get("role") not in ("system", "assistant", "user", "developer"):
            raise InvalidRequest("DriFox 酒馆连接不执行工具消息。")
        content = msg.get("content")
        if isinstance(content, list):
            if not all(isinstance(part, dict) and part.get("type") in ("text", "image_url") for part in content):
                raise InvalidRequest("仅支持文字和图片消息。")
        elif not isinstance(content, str):
            raise InvalidRequest("消息正文格式无效。")
        clean.append({k: msg[k] for k in ("role", "content", "name") if k in msg})
    route = routes[key]
    options = parameters(body)
    if route:
        selected = config(*route)
        if not selected or (selected.get("config_id"), selected.get("模型名称")) != route:
            raise InvalidRequest("所选服务商或模型已变更，请刷新模型列表。")
        options = {"API_KEY": "", **selected, **options}
    session = engine(
        "sillytavern",
        model_config_override=options,
        hook_policy_id="none",
        permission_strategy="auto_deny",
        agent_runtime="builtin",
    )
    return session, clean


def conversation(session):
    """仅提取主窗可见的用户与助手文字，不传系统提示、思考、工具及附件。"""
    rows = []
    for msg in session.get("messages", []):
        if not isinstance(msg, dict) or msg.get("role") not in ("user", "assistant"):
            continue
        if msg.get("is_hidden") or msg.get("hidden"):
            continue
        text = msg.get("content")
        if isinstance(text, list):
            text = "\n".join(
                item["text"]
                for item in text
                if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str)
            )
        if isinstance(text, str) and text.strip():
            rows.append({"is_user": msg["role"] == "user", "mes": text})
    return rows


def snapshot(chat):
    """只带入当前分支对话正文，不保存角色卡指令、隐藏消息、附件或连接设置。"""
    messages = []
    for row in chat.get("messages", []):
        if not isinstance(row, dict) or not isinstance(row.get("text"), str) or not row["text"].strip():
            continue
        text = row["text"]
        if chat.get("group") and not row.get("user") and row.get("name"):
            text = f"{row['name']}：{text}"
        messages.append({"role": "user" if row.get("user") else "assistant", "content": text})
    if not messages:
        raise ValueError("请先在酒馆中打开一段聊天。")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return {
        "session_id": str(uuid4()),
        "name": "酒馆 · " + str(chat.get("name") or "对话")[:80],
        "messages": messages,
        "message_count": len(messages),
        "system_prompt": "",
        "created_at": now,
        "last_updated": now,
        "is_temp": False,
        "user_edited_title": True,
        "metadata": {"source": "sillytavern"},
    }
