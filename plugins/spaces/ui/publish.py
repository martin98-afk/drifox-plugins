"""将站点和幻灯片导出为无需脚本和网络的独立 HTML。"""

import base64
import html
import re
from pathlib import Path

STYLE = """
*{box-sizing:border-box}body{margin:0;color:#191c1e;font:17px/1.65 system-ui,sans-serif}
article{max-width:760px;margin:6vh auto;padding:24px}p{margin:.5em 0;white-space:pre-wrap}
h1,h2,h3{line-height:1.35}blockquote{padding-left:16px;margin-left:0;border-left:3px solid #ddd}
main{height:100vh;overflow:auto;scroll-snap-type:y mandatory}
section{min-height:100vh;scroll-snap-align:start;display:flex;flex-direction:column;align-items:center;
justify-content:center;text-align:center;padding:6vw;font-size:clamp(20px,3vw,64px);overflow-wrap:anywhere}
nav{display:flex;gap:12px;align-items:center;margin-top:8vh;font-size:16px}
a{padding:10px 16px;border:1px solid #ddd;border-radius:20px;text-decoration:none;color:inherit}
article{overflow-wrap:anywhere}code{background:#eee;padding:2px 6px;border-radius:6px}
"""


def paragraph(text):
    text = html.escape(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    for prefix, tag in (
        ("### ", "h3"),
        ("## ", "h2"),
        ("# ", "h1"),
        ("&gt; ", "blockquote"),
    ):
        if text.startswith(prefix):
            return f"<{tag}>{text[len(prefix) :]}</{tag}>"
    if text == "---":
        return "<hr>"
    text = re.sub(r"^- \[[xX]\] ", "☑ ", text)
    text = text.replace("- [ ] ", "☐ ", 1) if text.startswith("- [ ] ") else text
    return "<p>" + text + "</p>"


def document(row):
    title = html.escape(row["title"])
    head = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
    <title>{title}</title><style>{STYLE}</style></head><body>"""
    if row["kind"] == "slides":
        slides = row["body"].split("\n---\n")
        chunks = []
        for i, s in enumerate(slides, 1):
            body = "".join(map(paragraph, s.splitlines()))
            if i == 1 and s == "## Luma Studio\nSelected works":
                art = base64.b64encode(
                    (
                        Path(__file__).resolve().parents[1] / "web/templates.jpg"
                    ).read_bytes()
                ).decode()
                body = f'<div style="width:76vw;aspect-ratio:16/9;background:url(data:image/jpeg;base64,{art}) 0 0/200% 100%"></div>'
            prev = f'<a href="#page{i - 1}">上一页</a>' if i > 1 else ""
            nxt = f'<a href="#page{i + 1}">下一页</a>' if i < len(slides) else ""
            chunks.append(
                f'<section id="page{i}">{body}<nav>{prev}{i} / {len(slides)}{nxt}</nav></section>'
            )
        content = "<main>" + "".join(chunks) + "</main>"
    else:
        content = (
            f"<article><h1>{title}</h1>"
            + "".join(map(paragraph, row["body"].splitlines()))
            + "</article>"
        )
    return (head + content + "</body></html>").encode()
