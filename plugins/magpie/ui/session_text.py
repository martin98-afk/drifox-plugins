"""会话窗口的纯文本预览与用户主动导出。"""

from html import escape


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            part["text"] for part in content if isinstance(part, dict) and isinstance(part.get("text"), str)
        )
    return ""


def _lines(messages):
    """仅呈现对话文本，既不加载附件，也不执行消息中的 HTML。"""
    for msg in messages:
        role = msg.get("role")
        text = _text(msg.get("content")).strip()
        if role not in ("assistant", "user") or not text or text.startswith("<system-reminder>"):
            continue
        speaker = "我" if role == "user" else "助手"
        when = str(msg.get("timestamp") or "").replace("T", " ")[:16]
        yield speaker, when, text, msg


def transcript(page, anchor, index, accent):
    parts = []
    for speaker, when, text, msg in _lines(page.get("messages", [])):
        if (anchor and msg.get("message_id") == anchor) or (
            index is not None and msg.get("message_index") == index
        ):
            speaker += " · 匹配正文"
        body = escape(text).replace("\n", "<br>")
        parts.append(
            f'<p style="color:{accent};margin-top:12px;margin-bottom:5px"><b>{speaker}</b>　{escape(when)}</p>'
            f'<p style="margin-top:0px;margin-bottom:14px">{body}</p>'
        )
    return "".join(parts)


def export_chat(history, sid, title, path, cancelled):
    """用户选好文件路径后才读取完整消息。保存失败或取消时原文件保持不变。"""
    from PyQt5.QtCore import QIODevice, QSaveFile

    messages = history["messages"](sid)
    if not messages or cancelled():
        return False
    output = QSaveFile(path)
    if not output.open(QIODevice.WriteOnly):
        return False
    try:
        count = 0
        for speaker, when, text, _ in _lines(messages):
            heading = f"# {' '.join(title.split())}\n\n" if not count else ""
            data = f"{heading}## {speaker}  {when}\n\n{text}\n\n".encode("utf-8")
            if cancelled() or output.write(data) != len(data):
                return False
            count += 1
        return bool(count and not cancelled() and output.commit())
    finally:
        if output.isOpen():
            output.cancelWriting()
