"""只使用临时图表和回环服务，不访问外部编辑器。"""

import base64
import http.client
import importlib.util
import sys
import time
import unittest
import zlib
from xml.etree import ElementTree as ET
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("drawio_test_ui", ROOT / "ui/__init__.py")
pkg = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = pkg
spec.loader.exec_module(pkg)
from drawio_test_ui import diagram, shell, svg_export  # noqa: E402

MODEL = '<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/><mxCell id="2" value="测试"><mxGeometry x="1"/></mxCell></root></mxGraphModel>'


def compress(xml):
    raw = zlib.compress(quote(xml).encode())[2:-4]
    return "<mxfile><diagram>" + base64.b64encode(raw).decode() + "</diagram></mxfile>"


class TestDiagram(unittest.TestCase):
    def test_compressed_file_and_change_tracking(self):
        old = diagram.validate(compress(MODEL))
        self.assertIn("测试", diagram.reference(old, old))
        changes = diagram.reference(old, MODEL.replace('x="1"', 'x="2"'))
        self.assertIn("修改 1 项", changes)
        self.assertIn("1/2", changes)
        self.assertIn("删除 1 项", diagram.reference(old, diagram.BLANK))
        self.assertIn("新增 1 项", diagram.reference(diagram.BLANK, old))

    def test_no_diff_for_pretty_printed_save(self):
        other = MODEL.replace('id="2" value="测试"', 'value="测试" id="2"').replace("><", ">\n   <")
        self.assertIn("未检测到", diagram.reference(MODEL, other))

    def test_reference_budget_in_utf8_bytes(self):
        long_text = MODEL.replace("测试", "x" * 170000)
        self.assertIn("x" * 170000, diagram.reference(MODEL, long_text))
        with self.assertRaisesRegex(ValueError, "256 KiB"):
            diagram.reference(MODEL, MODEL.replace("测试", "图" * 90000))

    def test_reject_invalid(self):
        for text in [
            "<html/>",
            None,
            "<!DOCTYPE mxfile><mxfile/>",
            "<mxGraphModel/>",
            "<mxfile><diagram/></mxfile>",
        ]:
            with self.assertRaises(ValueError):
                diagram.validate(text)
        for text in ["<mxfile><diagram>$$</diagram></mxfile>", compress("<html/>")]:
            with self.assertRaises(ValueError):
                diagram.expanded(text)

    def test_export_validation(self):
        self.assertEqual(
            diagram.decode_image("data:image/svg+xml,%3Csvg%20width%3D%271%27/%3E", "svg"), b"<svg width='1'/>"
        )
        png = b"\x89PNG\r\n\x1a\nabc"
        self.assertEqual(
            diagram.decode_image("data:image/png;base64," + base64.b64encode(png).decode(), "png"), png
        )
        with self.assertRaises(ValueError):
            diagram.decode_image("data:text/html;base64,QQ==", "png")

    def test_svg_background_multiline_and_external_links(self):
        data = """<svg xmlns="http://www.w3.org/2000/svg" xlink="http://www.w3.org/1999/xlink"
                  viewBox="0 0 741 520"><rect width="100%" height="100%" fill="#fff"/>
                  <switch><foreignObject/><text fill="#123"><tspan x="4" y="12">首行</tspan>
                  <tspan x="4" y="32">次行</tspan></text></switch>
                  <image xlink:href="file:///not-an-image"/></svg>""".encode()
        svg = svg_export.normalize(data)
        self.assertIn(b"xmlns:xlink=", svg)
        result = svg_export._for_qt(svg)
        root = ET.fromstring(result)
        rect = root.find("{*}rect")
        self.assertEqual((rect.get("width"), rect.get("height")), ("741", "520"))
        self.assertNotIn(b"file://", result)
        self.assertNotIn(b"foreignObject", result)
        self.assertEqual([(t.text, t.get("y")) for t in root.findall("{*}text")], [("首行", "12"), ("次行", "32")])
        with self.assertRaises(ValueError):
            svg_export.normalize(b"<!DOCTYPE svg><svg/>")

    def test_shell_has_only_one_static_route(self):
        server = shell.EditorShell()

        def request(path, host=None):
            con = http.client.HTTPConnection(server.address, timeout=2)
            try:
                con.request("GET", path, headers={"Host": host} if host else {})
                r = con.getresponse()
                return r.status, r.read()
            finally:
                con.close()

        try:
            self.assertEqual(request("/")[0], 404)
            self.assertEqual(request(server.route, "unrelated.invalid")[0], 404)
            status, content = request(server.route)
            self.assertEqual(status, 200)
            self.assertIn(b"event.source !== frame.contentWindow", content)
            self.assertIn(b"event.origin !== editorOrigin", content)
            self.assertNotIn(b"mxGraphModel", content)
        finally:
            server.stop()
        for _ in range(50):
            if server.fileno() < 0:
                break
            time.sleep(0.02)
        self.assertEqual(server.fileno(), -1)
