"""参考图下载与异步草稿回写；隔离 WebView，保留真实 Qt 图片识别。"""

import importlib
import sys
from collections import UserDict
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

image_module = pytest.importorskip("PyQt5.QtGui")


@pytest.fixture
def page_module(monkeypatch):
    package = ModuleType("ymyy_test_ui")
    package.__path__ = [str(Path(__file__).resolve().parents[1] / "ui")]
    webui = ModuleType("ymyy_test_ui.webui")
    webui.WebUIPage = object
    monkeypatch.setitem(sys.modules, package.__name__, package)
    monkeypatch.setitem(sys.modules, webui.__name__, webui)
    try:
        yield importlib.import_module("ymyy_test_ui.page")
    finally:
        for name in ("page", "data", "references"):
            sys.modules.pop(f"ymyy_test_ui.{name}", None)


def test_original_image_round_trip(page_module, tmp_path):
    source = tmp_path / "image.png"
    image = image_module.QImage(2, 2, image_module.QImage.Format_RGB32)
    image.fill(0)
    assert image.save(str(source))
    body = source.read_bytes()
    http = Mock(return_value={"ok": True, "status": 200, "body": body})
    url = "https://api.arenaofbias.icu/media/references/image.png"
    paths = page_module.download_references(http, [url, url], tmp_path / "cache")
    assert len(paths) == 1 and Path(paths[0]).read_bytes() == body
    assert Path(paths[0]).suffix == ".png"
    assert http.call_count == 1 and http.call_args.kwargs["binary"]
    http.return_value = {"ok": True, "status": 200, "body": b"<html>Not an image</html>"}
    with pytest.raises(RuntimeError, match="不是受支持的图片"):
        page_module.download_references(http, [url], tmp_path / "cache")


@pytest.mark.parametrize("changed", [None, "window_id", "session_id", "draft_key", "text", "attachments", "error"])
def test_only_original_draft_is_written(page_module, changed):
    page = object.__new__(page_module.YimoyiyangPage)
    original = {"available": True, "window_id": "w", "session_id": "s", "draft_key": "d", "text": "", "attachments": []}
    state = dict(original)
    if changed not in (None, "error"):
        state[changed] = ["another.png"] if changed == "attachments" else "changed"
    attach = Mock(return_value=["/image.png"])
    write = Mock()
    read = Mock(return_value=state)
    page.context = {"context_provider": lambda: {"capabilities": UserDict({
        "input.read": read, "input.attach": attach, "input.write": write,
    })}}
    page._reference_pending = ("1", "当前提示词变体", original)
    page.emit = Mock()
    result = {"error": "下载失败"} if changed == "error" else {"paths": ["/image.png"]}
    page._finish_reference_write(result)
    assert page._reference_pending is None
    if changed is None:
        attach.assert_called_once_with(["/image.png"], expected_session_id="s")
        write.assert_called_once_with("当前提示词变体", preserve_mentions=True)
        assert page.emit.call_args.args[1]["references"] == 1
    else:
        attach.assert_not_called()
        write.assert_not_called()
        assert "error" in page.emit.call_args.args[1]


def test_reference_rpc_uses_selected_variant_and_catalog_urls(page_module, monkeypatch, tmp_path):
    page = object.__new__(page_module.YimoyiyangPage)
    page._reference_pending = None
    page._index = page_module.data.CatalogIndex({"questions": [{
        "id": "task", "prompt": "默认", "promptVariants": [{"id": "long", "prompt": "长版"}],
        "references": [{"src": "media/references/original.png"}],
    }]})
    snapshot = {"available": True, "window_id": "w", "session_id": "s", "text": "", "attachments": []}
    http, attach = Mock(), Mock()
    page.context = {"capabilities": UserDict({
        "input.read": lambda **kw: snapshot, "input.attach": attach, "net.http": http,
        "storage.data_dir": tmp_path,
    })}
    signal = Mock()
    # 直接执行后台工作函数，只隔离线程调度、下载和回调投递。
    page._fetched = SimpleNamespace(emit=signal)
    monkeypatch.setattr(page_module.threading, "Thread", lambda *, target, **kw: SimpleNamespace(start=target))
    download = Mock(return_value=["/image.png"])
    monkeypatch.setattr(page_module, "download_references", download)
    assert page.rpc_use_prompt_with_references("task", "long", "42") == {"pending": True}
    assert page._reference_pending == ("42", "长版", snapshot)
    download.assert_called_once_with(http, ["https://api.arenaofbias.icu/media/references/original.png"],
                                     tmp_path / "plugin_data/yimoyiyang/references")
    signal.assert_called_once_with("references", {"paths": ["/image.png"]})
    attach.assert_not_called()
