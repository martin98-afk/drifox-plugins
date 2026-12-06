"""把模型的一次群聊决定转换为消息，并解析邀请的频道成员。"""

import json
import re


def invited(speakers, text, mentions):
    aliases = {}
    for speaker in speakers:
        for alias in (speaker["name"], speaker["agent"], speaker.get("ref")):
            if alias:
                aliases.setdefault(alias, speaker["agent"])
    targets = [
        aliases[name.lstrip("@")]
        for name in mentions
        if isinstance(name, str) and name.lstrip("@") in aliases
    ]
    if aliases and text:
        names = "|".join(
            re.escape(name) for name in sorted(aliases, key=len, reverse=True)
        )
        pattern = rf"(?<![A-Za-z0-9_.])@({names})(?![A-Za-z0-9_-])"
        targets.extend(aliases[m.group(1)] for m in re.finditer(pattern, text))
    return list(dict.fromkeys(targets))


def parse_reply(raw, stickers):
    text = re.sub(r"<plan>.*?</plan>\s*", "", raw, flags=re.S).strip()
    # 部分成员人格会在动作对象前输出草稿，仅在后面确有协议对象时移除。
    text = re.sub(
        r'^<strike>.*?</strike>\s*(?=(?:```(?:json)?\s*)?\{\s*"action"\s*:)',
        "", text, count=1, flags=re.S | re.I,
    )
    fenced = re.fullmatch(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.S | re.I)
    try:
        data = json.loads(fenced.group(1) if fenced else text)
    except ValueError:
        if re.match(
            r'^(?:```json\b|\{\s*"(?:action|sticker|mentions|text)"\s*:)', text, re.I
        ):
            text = ""
        data = None
    action, sticker, mentions = "send", "", []
    reply_to, reaction = "", ""
    if isinstance(data, dict):
        action = data.get("action", "send")
        if action not in ("send", "follow", "react", "pass"):
            action = "pass"
        text = data.get("text") if isinstance(data.get("text"), str) else ""
        text = text.strip()
        key = data.get("sticker")
        sticker = key if isinstance(key, str) and key in stickers else ""
        if isinstance(data.get("mentions"), list):
            mentions = data["mentions"]
        reply_to = str(data.get("reply_to") or "").strip()
        reaction_value = data.get("emoji") or data.get("reaction")
        reaction = reaction_value.strip() if isinstance(reaction_value, str) else ""
    elif text == "通过" or re.fullmatch(
        r"[\[（(]?\s*pass\s*[\]）)]?", text, flags=re.I
    ):
        action = "pass"
    return {
        "pass": action == "pass" or (not (text or sticker or mentions) and action != "react"),
        "text": text,
        "sticker": sticker,
        "mentions": mentions,
        "follow": action == "follow",
        "reply_to": reply_to,
        "reaction": reaction,
        "react": action == "react" and bool(reply_to and reaction),
    }
