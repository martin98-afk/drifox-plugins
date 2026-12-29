"""校验图表文件，解开标准压缩页面并按元素 ID 对照编辑结果。"""

import base64
import binascii
import re
import zlib
from urllib.parse import unquote_to_bytes
from xml.etree import ElementTree as ET

LIMIT = 12 * 1024 * 1024
BLANK = '<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/></root></mxGraphModel>'


def _parse(text):
    if not isinstance(text, str) or not text.strip() or len(text.encode()) > LIMIT:
        raise ValueError("请选择非空、大小不超过 12 MiB 的图表 XML。")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError("图表不能包含 DTD 或实体声明。")
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError("图表 XML 不完整，请检查源文件。") from exc


def validate(text):
    doc = _parse(text)
    if doc.tag == "mxGraphModel" and doc.find("root") is not None:
        return text
    if doc.tag == "mxfile" and doc.findall("diagram"):
        for page in doc.findall("diagram"):
            if page.find("mxGraphModel/root") is None and not (page.text or "").strip():
                raise ValueError("图表中存在空页面。")
        return text
    raise ValueError("需要完整的 draw.io 文件或 mxGraphModel。")


def expanded(text):
    """原件保持原编码，仅为发送给模型的副本解压。"""
    doc = _parse(text)
    remaining = LIMIT
    for page in doc.findall("diagram"):
        if page.find("mxGraphModel") is not None:
            continue
        try:
            raw = base64.b64decode((page.text or "").strip(), validate=True)
            codec = zlib.decompressobj(-15)
            raw = codec.decompress(raw, remaining + 1)
            if not codec.eof or len(raw) > remaining:
                raise ValueError
            remaining -= len(raw)
            model = _parse(unquote_to_bytes(raw).decode("utf-8"))
            if model.tag != "mxGraphModel":
                raise ValueError
            page.text = None
            page.append(model)
        except (ValueError, zlib.error, binascii.Error) as exc:
            raise ValueError("此文件不能展开为可读 XML，请先保存到本地。") from exc
    doc.attrib.pop("compressed", None)
    return doc


def _cells(doc):
    pages = doc.findall("diagram") or [doc]
    result = {}
    for i, page in enumerate(pages, 1):
        for node in page.findall(".//root/*"):
            key = node.get("id")
            if key and key not in {"0", "1"}:
                result[f"{i}/{key}"] = ET.canonicalize(
                    ET.tostring(node, encoding="unicode").strip(), strip_text=True
                )
    return result


def reference(original, latest):
    doc = expanded(latest)
    before, after = _cells(expanded(original)), _cells(doc)
    changes = []
    for label, keys in [
        ("新增", after.keys() - before.keys()),
        ("删除", before.keys() - after.keys()),
        ("修改", {key for key in before.keys() & after.keys() if before[key] != after[key]}),
    ]:
        if keys:
            changes.append(f"{label} {len(keys)} 项（页码/ID） " + "、".join(sorted(keys)[:30]))
    header = "相对本次载入的图表\n" + ("\n".join(changes) or "未检测到元素变化")
    text = header + "\n\n" + ET.tostring(doc, encoding="unicode")
    if len(text.encode("utf-8")) > 256 * 1024:
        raise ValueError("图表与摘要超过主窗引用上限 256 KiB，请先保存文件，在主窗引用文件路径。")
    return text


def decode_image(data, fmt):
    mime = {"svg": "image/svg+xml", "png": "image/png"}[fmt]
    if not isinstance(data, str) or len(data) > 4 * LIMIT:
        raise ValueError("未取得图像或图像太大。")
    head, _, encoded = data.partition(",")
    if head.split(";")[0] != "data:" + mime:
        raise ValueError("导出类型不匹配。")
    raw = base64.b64decode(encoded, validate=True) if ";base64" in head else unquote_to_bytes(encoded)
    if fmt == "png" and not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("未取得 PNG 图像。")
    if fmt == "svg" and not re.search(rb"<svg[\s>]", raw[:2048]):
        raise ValueError("未取得 SVG 图像。")
    return raw
