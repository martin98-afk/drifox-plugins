"""兼容内嵌浏览器导出的 SVG，并用 Qt 从同一矢量图生成 PNG。"""

import re
from xml.etree import ElementTree as ET

_SVG = "{http://www.w3.org/2000/svg}"
_XLINK = b' xlink="http://www.w3.org/1999/xlink"'
_OMIT = {_SVG + tag for tag in ("style", "script", "foreignObject", "animate", "set")}


def normalize(data):
    """部分 Servo 版本会丢失根节点上 xlink 命名空间声明的前缀。"""
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("导出内容含有实体或文档类型声明。")
    if _XLINK in data[:2048] and b"xmlns:xlink=" not in data[:2048]:
        data = data.replace(_XLINK, b' xmlns:xlink="http://www.w3.org/1999/xlink"', 1)
    return data


def _for_qt(data):
    """只使用矢量内容和编辑器自带的纯文本后备标签，不加载外部资源。"""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValueError("无法解析矢量图，请先保存源文件。") from exc
    if root.tag != _SVG + "svg":
        raise ValueError("导出的 SVG 缺少根节点。")
    # Qt 5 把背景矩形的 100% 解析为 100 像素。保留透明背景或实际页面颜色。
    bounds = root.get("viewBox", "").replace(",", " ").split()
    if len(bounds) == 4:
        for rect in root.findall(_SVG + "rect"):
            for key, value in zip(("width", "height"), bounds[2:]):
                if rect.get(key) == "100%":
                    rect.set(key, value)
    # 先展开内部多行文本，再将外层 switch 替换为已展开的内容。
    for node in reversed(list(root.iter())):
        node.attrib.pop("style", None)
        for key in list(node.attrib):
            if key.rsplit("}", 1)[-1] == "href":
                url = node.attrib[key].strip()
                if not url.startswith("#") and not re.match(
                    r"data:image/(?:png|jpeg|gif|webp);base64,", url, re.I
                ):
                    del node.attrib[key]
        children = []
        for child in node:
            if child.tag in _OMIT:
                continue
            if child.tag == _SVG + "switch":
                children.extend(part for part in child if part.tag != _SVG + "a")
            elif (
                child.tag == _SVG + "text"
                and len(child)
                and all(t.tag == _SVG + "tspan" and "y" in t.attrib for t in child)
            ):
                for line in child:
                    line.tag = child.tag
                    line.attrib = {**child.attrib, **line.attrib}
                    children.append(line)
            else:
                children.append(child)
        node[:] = children
    # 使用本地元素名，避免改动其他插件共享的 ElementTree 命名空间表。
    for node in root.iter():
        node.tag = node.tag.removeprefix(_SVG)
        uri = node.attrib.pop("{http://www.w3.org/1999/xlink}href", None)
        if uri is not None:
            node.set("xlink:href", uri)
    root.set("xmlns", _SVG[1:-1])
    root.set("xmlns:xlink", "http://www.w3.org/1999/xlink")
    try:
        return ET.tostring(root, encoding="utf-8")
    except RecursionError as exc:
        raise ValueError("图表嵌套过深，请改用 SVG 导出。") from exc


def png(data):
    try:
        from PyQt5.QtCore import QBuffer, QIODevice, Qt
        from PyQt5.QtGui import QImage, QPainter
        from PyQt5.QtSvg import QSvgRenderer
    except ImportError as exc:
        raise ValueError("当前宿主未包含 Qt SVG 渲染器，请导出 SVG。") from exc

    renderer = QSvgRenderer(_for_qt(data))
    size = renderer.defaultSize()
    if not renderer.isValid() or size.isEmpty():
        raise ValueError("本机无法渲染此图，请导出 SVG。")
    if size.width() * size.height() > 32000000 or max(size.width(), size.height()) > 32767:
        raise ValueError("图像过大，请改用 SVG 导出。")
    image = QImage(size, QImage.Format_ARGB32_Premultiplied)
    if image.isNull():
        raise ValueError("内存不足，请改用 SVG 导出。")
    image.fill(Qt.transparent)
    painter = QPainter(image)
    try:
        renderer.render(painter)
    finally:
        painter.end()
    out = QBuffer()
    if not out.open(QIODevice.WriteOnly) or not image.save(out, "PNG"):
        raise ValueError("PNG 编码失败，请改用 SVG 导出。")
    return bytes(out.data())
