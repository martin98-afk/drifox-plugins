# -*- coding: utf-8 -*-
"""文件设计窗口：整窗一个 WebView，顶栏/菜单/确认框/状态条都是页面内 HTML。

工具栏按钮（打开/拾取/标注/更多菜单）经 QWebChannel 桥 docxbridge 回到本类，
不再用任何 Qt 按钮、菜单或状态栏控件。
拾取：页面内 JS 点击监听回传锚点与矩形，Python 裁剪截图并回填。
标注：标注态点击元素弹注释框，角标编号；「发送标注」把全部注释一次性回填。
分页：sectPr 页面尺寸 + JS 装箱分页，页眉页脚随页重复。
"""

import hashlib
import json
import tempfile
from pathlib import Path

from PyQt5.QtCore import QFile, QEvent, QUrl
from PyQt5.QtWidgets import QFileDialog, QVBoxLayout, QWidget
from drifox_zero.sdk import WebView
from PyQt5.QtWebChannel import QWebChannel

from .chrome import (
    EMPTY_FORMAT_ORDER,
    KIND_LABELS,
    css_vars,
    empty_page,
    inject_page,
    js_json,
)
from .external_open import open_in_system
from .formats import SUPPORTED_SUFFIXES, spec_for, suffix_label
from .html_renderer import render_html
from .picker import DocxBridge, capture_view_rect, write_ref
from .pick_format import (
    format_annotations,
    format_batch_pick,
    format_pick,
    normalize_annotations,
)
from .preview_assets import PreviewAssets
from .theme import theme_colors

_CURRENT_CARD = None


def _get_current_card():
    return _CURRENT_CARD


class DocxWindowCard(QWidget):
    """文件设计浮动卡片。widget 契约：__init__(parent=None) + show_card + set_context_provider。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        global _CURRENT_CARD
        _CURRENT_CARD = self

        self._context_provider = None
        self._blocks = []
        self._pptx_model = None
        self._generic_model = None
        self._generic_mode = ""
        self._mode = "docx"
        self._current_path = ""
        self._pick_on = False
        self._annotate_on = False
        self._count = 0
        self._annotations = []
        self._annotations_dirty = False
        self._preview_assets = None
        self._fs = 15
        self._accent_hex = "#66c6ff"
        self._outer_bg = "#1d2533"
        self._ff = "Microsoft YaHei"
        self._theme = {}
        self._theme_vars = {}
        self._last_status = ""
        self._setup_ui()
        self._setup_webchannel()
        self._apply_theme()
        self._load_empty()
        self.setAcceptDrops(True)
        try:
            from drifox_zero.sdk import theme_manager

            theme_manager.register_refresh_target(self)
        except Exception:
            pass

    def set_context_provider(self, provider):
        self._context_provider = provider

    def show_card(self):
        self.refresh_theme()
        self.setVisible(True)

    def refresh_theme(self):
        self._apply_theme()

    # ── UI 搭建 ──

    def _setup_ui(self):
        self.setMinimumSize(280, 220)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._view = WebView(self)
        root.addWidget(self._view, 1)

    def _setup_webchannel(self):
        self._bridge = DocxBridge(self)
        self._channel = QWebChannel(self._view.page())
        self._channel.registerObject("docxbridge", self._bridge)
        self._view.page().setWebChannel(self._channel)
        self._view.loadFinished.connect(self._on_page_loaded)
        self._ensure_drop_filter()

    def _on_page_loaded(self, *args):
        """新页面加载完成：拖拽过滤器 + 主题变量 + 状态（导航会清掉页面内状态）。"""
        self._ensure_drop_filter()
        self._push_theme()
        self._push_ui_state()
        if self._last_status:
            self._set_status(self._last_status)

    def _ensure_drop_filter(self, *args):
        """把拖拽过滤器幂等装到 WebEngine 内部 delegate（focusProxy）上。

        预览区被 QWebEngineView 铺满，拖拽事件的第一接收者是内部 delegate
        （RenderWidgetHostViewQtDelegateWidget，即 focusProxy），落在父窗口的
        dragEnterEvent/dropEvent 永远收不到。delegate 在页面加载/显示后才就绪
        且可能重建，按宿主 card_viewers 同款模式在 loadFinished/showEvent 补装
        （不能用 ChildAdded，delegate 构造期直挂不发该事件）。
        """
        try:
            fp = self._view.focusProxy()
        except RuntimeError:
            return
        if fp is None or fp is getattr(self, "_drop_filter_target", None):
            return
        fp.installEventFilter(self)
        self._drop_filter_target = fp

    def showEvent(self, event):
        super().showEvent(event)
        self._ensure_drop_filter()

    def eventFilter(self, obj, ev):
        if obj is getattr(self, "_drop_filter_target", None):
            t = ev.type()
            if t in (QEvent.DragEnter, QEvent.DragMove):
                if ev.mimeData().hasUrls():
                    ev.acceptProposedAction()
                    self._drop_hint(True)
                    return True
                ev.ignore()
                return True
            if t == QEvent.DragLeave:
                self._drop_hint(False)
                return super().eventFilter(obj, ev)
            if t == QEvent.Drop:
                self._drop_hint(False)
                if ev.mimeData().hasUrls():
                    self.dropEvent(ev)
                    ev.acceptProposedAction()
                    return True
                ev.ignore()
                return True
        return super().eventFilter(obj, ev)

    def _drop_hint(self, on):
        self._run_js("window.__ui && window.__ui.dropOn(%s)" % ("true" if on else "false"))

    def _apply_theme(self):
        c = theme_colors(self)
        self._theme = c
        self._theme_vars = css_vars(c)
        self._accent_hex = c["accent"]
        self._outer_bg = c["raised"]
        self._ff = c["ff"]
        self._push_theme()

    # ── WebView 外壳状态同步 ──

    def _run_js(self, code):
        try:
            self._view.page().runJavaScript(code)
        except Exception:
            pass

    def _push_theme(self):
        if self._theme_vars:
            self._run_js("window.__ui && window.__ui.setTheme(%s)" % js_json(self._theme_vars))

    def _kind_label(self):
        if not self._current_path:
            return ""
        suffix = Path(self._current_path).suffix.lower()
        return KIND_LABELS.get(suffix, suffix.lstrip(".").upper()[:6])

    def _ui_state(self):
        return {
            "doc": Path(self._current_path).name if self._current_path else "",
            "kind": self._kind_label(),
            "ready": bool(self._current_path),
            "pick": self._pick_on,
            "annotate": self._annotate_on,
            "count": len(self._annotations),
            "dirty": self._annotations_dirty,
        }

    def _push_ui_state(self):
        self._run_js("window.__ui && window.__ui.setState(%s)" % js_json(self._ui_state()))

    def _set_status(self, text):
        self._last_status = text
        self._run_js("window.__ui && window.__ui.status(%s)" % js_json(text))

    def _load_empty(self):
        """未打开文档时的欢迎页（同样带顶栏，可直接点打开或拖入文件）。"""
        formats = []
        for suffix in EMPTY_FORMAT_ORDER:
            if suffix not in SUPPORTED_SUFFIXES:
                continue
            label = KIND_LABELS.get(suffix, suffix.lstrip(".").upper())
            if label not in formats:
                formats.append(label)
        self._load_html(empty_page(formats=formats))

    # ── 打开文档 ──

    def _on_open_clicked(self):
        from .formats import SUPPORTED_SUFFIXES

        patterns = " ".join("*" + s for s in SUPPORTED_SUFFIXES)
        path, _ = QFileDialog.getOpenFileName(
            self, "打开文件", "", f"支持的文件 ({patterns})"
        )
        if path:
            self.open_path(path)

    def on_card_revealed(self, payload):
        path = payload.get("path")
        return bool(path and self.open_path(path))

    def open_path(self, path):
        """解析并渲染受支持格式。供工具侧调用；返回是否成功。"""
        p = Path(path)
        if not p.is_file():
            self._set_status(f"文件不存在: {path}")
            return False
        suffix = p.suffix.lower()
        spec = spec_for(suffix)
        if spec is None:
            self._set_status(f"仅支持 {suffix_label()} 文件")
            return False
        if self._annotations_dirty and not self._save_annotations("标注已补存"):
            return False
        try:
            return self._render_path(p, spec)
        except Exception as exc:
            self._set_status(f"渲染失败：{exc}")
            return False

    def _render_path(self, p, spec):
        suffix = p.suffix.lower()
        if spec["generic"]:
            return self._open_generic(p, spec)
        if suffix == ".pptx":
            return self._open_pptx(p)
        try:
            from .docx_parser import docx_header_footer, docx_page_setup, parse_document
            blocks = parse_document(str(p))
        except ImportError as exc:
            self._set_status(f"缺少 Word 解析组件，请修复插件依赖后再试：{exc}")
            return False
        except Exception as e:
            self._set_status(f"解析失败: {e}")
            return False
        restored = self._load_annotations(str(p))
        html = render_html(
            blocks,
            outer=self._outer_bg,
            accent=self._accent_hex,
            page_setup=docx_page_setup(str(p)),
            hdr_ftr=docx_header_footer(str(p)),
            restored=restored,
        )
        self._reset_state("docx")
        self._reset_assets(p)
        self._blocks = blocks
        self._current_path = str(p)
        self._annotations = list(restored)
        self._load_html(html)
        note = f"，恢复 {len(restored)} 条历史标注" if restored else ""
        self._set_status(f"已打开 {p.name}（{len(blocks)} 个块）{note}；「标注」读文档写注释，「发送标注」统一交给模型")
        return True

    def _open_generic(self, p, spec):
        """xmind / xlsx / csv / mermaid：注册表 parse → render → 复用拾取/标注桥。"""
        try:
            model = spec["parse"](str(p))
        except ImportError as e:
            self._set_status(f"格式支持不可用（缺依赖）: {e}")
            return False
        except Exception as e:
            self._set_status(f"解析失败: {e}")
            return False
        restored = self._load_annotations(str(p))
        try:
            html = spec["render"](
                model, outer=self._outer_bg, accent=self._accent_hex, restored=restored
            )
        except Exception as e:
            self._set_status(f"渲染失败: {e}")
            return False
        self._reset_state(spec["mode"])
        self._reset_assets(p)
        self._generic_model = model
        self._generic_mode = spec["mode"]
        self._current_path = str(p)
        self._annotations = list(restored)
        self._load_html(html)
        note = f"，恢复 {len(restored)} 条历史标注" if restored else ""
        warn = "（内容超上限已截断）" if model.get("truncated") else ""
        self._set_status(
            f"已打开 {p.name}（{spec['status']}）{note}{warn}；「拾取」取元素，「标注」写注释"
        )
        return True

    def _reset_state(self, mode):
        self._mode = mode
        self._blocks = []
        self._pptx_model = None
        self._generic_model = None
        self._generic_mode = "" if mode in ("docx", "pptx") else mode
        self._current_path = ""
        self._count = 0
        self._pick_on = False
        self._annotate_on = False

    def _preview_dir(self):
        """预览 HTML 与图片资产的落盘目录（HTML 与 preview_assets/ 同级）。"""
        try:
            from drifox_zero.sdk import caps_for

            # 必须 resolve：开发宿主 get_app_data_dir() 返回相对路径 .drifox，
            # 相对路径进 QUrl.fromLocalFile 生成 file:.drifox/... 畸形 URL → ERR_FILE_NOT_FOUND
            root = Path(str(caps_for("storage.data_dir", plugin="file-designer", surface="ui"))).resolve()
        except Exception:
            root = Path.home() / ".drifox"
        d = root / "plugin_data" / "file-designer"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _preview_file(self):
        """大 HTML 落盘文件（两个名字轮换，避免同 URL 缓存）。"""
        d = self._preview_dir()
        self._pv_flip = not getattr(self, "_pv_flip", False)
        return d / ("preview_a.html" if self._pv_flip else "preview_b.html")

    def _reset_assets(self, path):
        """按文档重建图片资产目录：图片落盘后拖出预览即带真实文件名。"""
        try:
            self._preview_assets = PreviewAssets(self._preview_dir(), Path(path).stem)
        except Exception:
            self._preview_assets = None

    def _inline_qwebchannel(self, html):
        """qwebchannel.js 内联（QFile 读 qrc 资源）：file:// 加载路径下拾取/标注桥照常可用。"""
        tag = '<script src="qrc:///qtwebchannel/qwebchannel.js"></script>'
        if tag not in html:
            return html
        try:
            f = QFile(":/qtwebchannel/qwebchannel.js")
            if not f.open(QFile.ReadOnly):
                return html
            data = bytes(f.readAll()).decode("utf-8", "replace")
            f.close()
            return html.replace(tag, f"<script>{data}</script>", 1)
        except Exception:
            return html

    def _load_html(self, html):
        """注入统一网页面外壳后加载。

        >1.5MB 走本地文件加载：setHtml 超 ~2MB 静默不渲染（售前 PPT 39MB HTML
        表现为状态栏「已打开」但内容不刷新）。图片落盘后也必须走 file://：
        setHtml 的 http baseUrl 下 file 子资源被 Chromium 拦掉。"""
        html = inject_page(html, theme=self._theme, state=self._ui_state())
        # Servo 直接从本地文档加载生成的 HTML，图片按本次预览目录解析。
        if getattr(self._view, "supportsLocalHtmlChannel", False):
            if self._preview_assets is not None:
                html, _ = self._preview_assets.rewrite_html(html)
            self._view.setHtml(html, QUrl.fromLocalFile(str(self._preview_dir()) + "/"))
            return
        payload = self._inline_qwebchannel(html)
        has_assets = False
        if self._preview_assets is not None:
            payload, has_assets = self._preview_assets.rewrite_html(payload)
        try:
            size = len(payload.encode("utf-8"))
        except Exception:
            size = len(payload)
        if size <= 1_500_000 and not has_assets:
            self._view.setHtml(payload, QUrl("http://file-designer.local/"))
            return
        f = self._preview_file()
        try:
            f.write_text(payload, encoding="utf-8")
        except Exception:
            self._view.setHtml(payload, QUrl("http://file-designer.local/"))
            return
        self._view.load(QUrl.fromLocalFile(str(f)))

    def _open_pptx(self, p):
        """pptx：固定画布绝对定位渲染，拾取/标注复用同一套桥。"""
        try:
            from .pptx_parser import parse_presentation
            from .pptx_renderer import render_pptx_html
        except Exception as e:
            self._set_status(f"pptx 支持不可用: {e}")
            return False
        try:
            model = parse_presentation(str(p))
        except Exception as e:
            self._set_status(f"解析失败: {e}")
            return False
        restored = self._load_annotations(str(p))
        html = render_pptx_html(
            model, outer=self._outer_bg, accent=self._accent_hex, restored=restored
        )
        self._reset_state("pptx")
        self._reset_assets(p)
        self._pptx_model = model
        self._current_path = str(p)
        self._annotations = list(restored)
        self._load_html(html)
        note = f"，恢复 {len(restored)} 条历史标注" if restored else ""
        self._set_status(
            f"已打开 {p.name}（{len(model['slides'])} 页）{note}；「拾取」取元素，「标注」写注释"
        )
        return True

    # ── 拾取 ──

    def toggle_pick(self):
        self.set_pick_mode(not self._pick_on)

    def set_pick_mode(self, on):
        self._pick_on = bool(on)
        if on:
            self._annotate_on = False
        self._push_ui_state()
        if on:
            self._set_status("拾取模式：点击文档元素回填输入框（Esc 退出）")
        else:
            self._set_status("拾取模式已退出")

    # ── 标注 ──

    def toggle_annotate(self):
        self.set_annotate_mode(not self._annotate_on)

    def set_annotate_mode(self, on):
        self._annotate_on = bool(on)
        if on:
            self._pick_on = False
        self._push_ui_state()
        if on:
            self._set_status("标注模式：点击元素写注释，通读完点「发送标注」统一交给模型（Esc 退出）")
        else:
            self._set_status("标注模式已退出")

    def on_annotation_added(self, anchors_json, comment, seq, snippet, x, y, w, h,
                            styles_json=""):
        shot = capture_view_rect(self._view, x, y, w, h)
        try:
            anchors = json.loads(anchors_json)
        except (ValueError, TypeError):
            anchors = []
        try:
            styles = json.loads(styles_json) if styles_json else {}
        except (ValueError, TypeError):
            styles = {}
        item = {"anchors": anchors or ["?"], "comment": comment, "seq": seq,
                "snippet": snippet, "shot": str(shot) if shot else None}
        if isinstance(styles, dict) and styles:
            item["styles"] = styles
        self._annotations.append(item)
        self._save_annotations(f"已保存第 {seq} 条标注（共 {len(self._annotations)} 条，Esc 退出）")

    def on_annotation_updated(self, seq, comment):
        for a in self._annotations:
            if str(a.get("seq")) == str(seq):
                a["comment"] = comment
        self._save_annotations(f"标注 #{seq} 已更新")

    def on_annotation_deleted(self, seq):
        before = len(self._annotations)
        self._annotations = [a for a in self._annotations if str(a.get("seq")) != str(seq)]
        if len(self._annotations) == before:
            return
        for i, a in enumerate(self._annotations, 1):
            a["seq"] = i
        self._save_annotations(f"已删除标注，剩余 {len(self._annotations)} 条")

    def request_clear_annotations(self):
        """菜单「清空标注」：先在页面内弹确认框，确认后经桥回调 _clear_annotations。"""
        if not self._annotations:
            self._set_status("当前没有标注")
            return
        self._run_js("window.__ui && window.__ui.confirmClear(%d)" % len(self._annotations))

    def _clear_annotations(self):
        if not self._annotations:
            self._set_status("当前没有标注")
            return
        self._annotations = []
        self._run_js("window.__clearAnnotations && window.__clearAnnotations();")
        self._save_annotations("已清空全部标注")

    def _reload_document(self):
        """重新解析当前文档（外部修改后刷新预览，保留拾取计数与标注）。"""
        if not self._current_path:
            self._set_status("尚未打开文档")
            return
        count = self._count
        if self.open_path(self._current_path):
            self._count = count
            self._set_status(f"已重新加载 {Path(self._current_path).name}")

    def _open_external(self):
        """用系统默认程序打开当前文档（绕过拦截）"""
        if not self._current_path:
            self._set_status("尚未打开文档")
            return
        try:
            open_in_system(self._current_path)
            self._set_status(f"已用系统默认程序打开: {Path(self._current_path).name}")
        except Exception as e:
            self._set_status(f"系统打开失败: {e}")

    def _annotations_path(self, path=None):
        try:
            from drifox_zero.sdk import caps_for

            root = Path(str(caps_for("storage.data_dir", plugin="file-designer", surface="ui")))
        except Exception:
            root = Path.home() / ".drifox"
        key = hashlib.md5((path or self._current_path).encode("utf-8")).hexdigest()[:12]
        d = root / "plugin_data" / "file-designer" / "annotations"
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{key}.json"

    def _save_annotations(self, message="标注已重新保存"):
        """同目录写完整后再替换，写失败时保留草稿和上一版文件。"""
        temp = None
        try:
            path = self._annotations_path()
            with tempfile.NamedTemporaryFile(
                dir=path.parent, mode="w", encoding="utf-8", delete=False
            ) as stream:
                temp = Path(stream.name)
                json.dump(self._annotations, stream, ensure_ascii=False, indent=1)
            temp.replace(path)
        except (OSError, ValueError, TypeError) as exc:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass
            self._annotations_dirty = True
            self._set_status(f"标注尚未保存，草稿保留在当前窗口。请检查存储后重试：{exc}")
        else:
            self._annotations_dirty = False
            self._set_status(message)
        self._push_ui_state()
        return not self._annotations_dirty

    def _load_annotations(self, path=None):
        try:
            f = self._annotations_path(path)
            if f.is_file():
                return normalize_annotations(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            pass
        return []

    def _ref_title(self, label):
        """引用附件标题（输入框附件栏显示；宿主按 48 字符截断文件名）。"""
        name = Path(self._current_path).name if self._current_path else ""
        if len(name) > 22:
            name = name[:20] + "…"
        return f"{label} · {name}" if name else label

    def _send_annotations(self):
        if not self._annotations:
            self._set_status("没有可发送的标注（先进入「标注」模式写注释）")
            return
        text = format_annotations(
            self._current_path or "?", self._annotations, mode=self._mode
        )
        title = self._ref_title(f"标注 {len(self._annotations)} 条")
        if write_ref(title, text):
            self._set_status(f"已把 {len(self._annotations)} 条标注以引用形式放进输入框")
        else:
            self._set_status("发送失败（能力 input.write 不可用）")

    def on_element_picked(self, anchor, x, y, w, h, preview):
        shot = capture_view_rect(self._view, x, y, w, h)
        self._count += 1
        text = format_pick(
            self._count,
            self._current_path or "?",
            anchor,
            self._lookup_block(anchor),
            preview,
            str(shot) if shot else None,
            include_guide=(self._count == 1),
            mode=self._mode,
        )
        title = self._ref_title(f"拾取 #{self._count}")
        if write_ref(title, text):
            self._set_status(f"已把元素 #{self._count} 以引用形式放进输入框（Esc 退出）")
        else:
            self._set_status("已拾取，但输入框写入失败（能力 input.write 不可用）")

    def on_elements_picked(self, items_json, x, y, w, h):
        """框选批量拾取：一张选框截图 + 逐元素连号回填（截图仅首条携带）。"""
        try:
            items = json.loads(items_json)
        except (ValueError, TypeError):
            return
        items = [it for it in items if isinstance(it, dict) and it.get("anchor")]
        if not items:
            return
        shot = capture_view_rect(self._view, x, y, w, h)
        blocks = {it["anchor"]: self._lookup_block(it["anchor"]) for it in items}
        text = format_batch_pick(
            self._count, self._current_path or "?", items, blocks,
            str(shot) if shot else None, mode=self._mode,
            first_guide=(self._count == 0),
        )
        self._count += len(items)
        title = self._ref_title(f"框选 {len(items)} 个元素")
        if write_ref(title, text):
            self._set_status(f"框选拾取 {len(items)} 个元素，已以引用形式放进输入框（Esc 退出）")
        else:
            self._set_status("已拾取，但输入框写入失败（能力 input.write 不可用）")

    def _lookup_block(self, anchor):
        """锚点 → 所在块（单元格锚点返回其表格块）；找不到返回 None。"""
        if self._mode == "pptx":
            return self._lookup_pptx_shape(anchor)
        if self._generic_model is not None:
            try:
                return self._generic_model["lookup"](anchor)
            except Exception:
                return None
        idx_s = anchor.split(":", 1)[0]
        for b in self._blocks:
            if b["anchor"] == idx_s:
                return b
        return None

    def _lookup_pptx_shape(self, anchor):
        try:
            si, idx = (int(x) for x in anchor.split(":", 1))
            sh = self._pptx_model["slides"][si]["shapes"][idx]
        except Exception:
            return None
        kind = sh.get("kind")
        if kind == "table":
            rows = [[{"text": c.get("text") or ""} for c in row] for row in sh.get("rows") or []]
            return {"kind": "table", "style": "表格", "rows": rows, "text": ""}
        if kind == "text":
            text = "\n".join(
                "".join(r.get("text") or "" for r in p.get("runs") or [])
                for p in sh.get("paras") or []
            )
            return {"kind": "text", "style": "文本框", "text": text}
        if kind == "image":
            return {"kind": "image", "style": "图片", "text": ""}
        return {"kind": kind or "shape", "style": "形状", "text": ""}

    # ── 缩放 ──

    def _zoom(self, delta):
        self._fs = max(11, min(24, self._fs + delta))
        if self._generic_model is not None:
            zoom = round(self._fs / 15.0, 2)
            if self._generic_mode in ("xmind", "xlsx", "csv"):
                # 铺满布局下 body.zoom 会破坏 100vh 测量，改走页面内缩放入口
                self._view.page().runJavaScript(
                    f"window.__setZoom && window.__setZoom({zoom});"
                )
            else:
                self._view.page().runJavaScript(
                    f"document.body.style.zoom='{zoom}';"
                )
            self._set_status(f"缩放 {int(zoom * 100)}%")
            return
        if self._mode == "pptx":
            zoom = round(self._fs / 15.0, 2)
            self._view.page().runJavaScript(
                f"var d=document.getElementById('deck'); if(d) d.style.zoom='{zoom}';"
            )
            self._set_status(f"幻灯片缩放 {int(zoom * 100)}%")
            return
        self._view.page().runJavaScript(
            f"document.documentElement.style.setProperty('--doc-fs', '{self._fs}px');"
            " setTimeout(function(){ if (window.paginate) paginate(); }, 30);"
        )
        self._set_status(f"正文字号 {self._fs}px（已重新分页）")

    # ── 拖拽 ──

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        event.acceptProposedAction()

    def dropEvent(self, event):
        self._drop_hint(False)
        opened = False
        for url in event.mimeData().urls():
            p = url.toLocalFile()
            if p.lower().endswith(tuple(SUPPORTED_SUFFIXES)):
                self.open_path(p)
                opened = True
                break
        if not opened:
            self._set_status(f"仅支持 {suffix_label()} 文件")
