"""真实 DriFox 组件的工坊集成测试。宿主内部装配仅存在于仓库测试，不随插件分发。"""
import importlib.util
import json
import os
import sys
import types
from pathlib import Path

import pytest

pytest.importorskip("plugins.qt_frontend")

workshop_path = Path(__file__).resolve().parents[1] / "plugins/prompt-enhancer/tests/test_workshop.py"
spec = importlib.util.spec_from_file_location("_prompt_workshop_cases", workshop_path)
workshop_tests = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = workshop_tests
spec.loader.exec_module(workshop_tests)
pkg = workshop_tests.pkg
qapp = workshop_tests.qapp
isolated_utils = workshop_tests.isolated_utils
editor = workshop_tests.editor
PLUGIN_ROOT = workshop_tests.PLUGIN_ROOT
_servo_checks = workshop_tests._servo_checks


def test_host_mentions_and_undo_after_emoji(pkg, isolated_utils):
    from plugins.qt_frontend.widgets.bottom_input_area import SendableTextEdit

    area = SendableTextEdit()
    paths = ["/foo/报告.txt", "/bar/报告.txt"]
    before = "请比较[[报告.txt]]和[[报告.txt]]"
    area.setPlainText(before)
    area.convert_placeholders_to_mentions(paths)
    window = types.SimpleNamespace(input_area=area, _attachments=paths)
    workshop_tests._input_caps(window)["input.write"]("🌟整理📝", preserve_mentions=True)
    assert area.toPlainText() == "🌟整理📝\n[[报告.txt]] [[报告.txt]]"
    assert area.document().toRawText().count("\ufffc") == 2
    assert area.textCursor().position() == area.document().characterCount() - 1
    area.undo()
    assert area.toPlainText() == before
    assert area.document().toRawText().count("\ufffc") == 2
    area.close()


def test_host_media_stays_in_attachment_bar(pkg, isolated_utils):
    from plugins.qt_frontend.widgets.bottom_input_area import SendableTextEdit

    area = SendableTextEdit()
    paths = ["/foo/照片.png"]
    area.setPlainText("请比较[[照片.png]]")
    area.convert_placeholders_to_mentions(paths)
    assert area.toPlainText() == "请比较"
    window = types.SimpleNamespace(input_area=area, _attachments=paths.copy())
    workshop_tests._input_caps(window)["input.write"]("看图", preserve_mentions=True)
    assert area.toPlainText() == "看图"
    area.undo()
    assert area.toPlainText() == "请比较"
    assert window._attachments == paths
    area.close()


@pytest.mark.skipif(os.environ.get("DRIFOX_TEST_SERVO") != "1", reason="需本机安装 Servo 运行时")
def test_settings_in_host_navigation(pkg, qapp, isolated_utils, editor, monkeypatch):
    """设置先建、插件后加载，弹窗应直达同一页，随后能缩放和切页回显。"""
    from PyQt5.QtCore import QEvent, QPoint, Qt
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QListWidget
    from plugins.qt_frontend.widgets.cards import global_card_controller
    from plugins.qt_frontend.widgets.cards.settings.llm_settings_card import LLMSettingsCard

    from plugins.qt_frontend.ui_plugin_registry import UIPluginRegistry

    registry = UIPluginRegistry()
    monkeypatch.setattr(UIPluginRegistry, "_instance", registry)
    key = "tab:prompt-enhancer:workshop"
    settings = LLMSettingsCard()
    controller = global_card_controller.GlobalCardController.__new__(global_card_controller.GlobalCardController)
    controller._settings_popup = settings
    controller._settings_request_timer = None
    controller._card_manager = types.SimpleNamespace(is_card_visible=lambda *a: settings.isVisible())
    controller.open_settings = settings.show
    monkeypatch.setattr(global_card_controller, "get_global_card_controller", lambda: controller)
    try:
        settings.set_fullwindow_mode(True)
        settings.resize(1050, 718)
        settings.show()
        assert key not in settings._nav_buttons
        pkg._register_settings_ui(registry)
        assert not registry.get_settings_cards()
        manifest = json.loads((PLUGIN_ROOT / ".drifox-plugin/plugin.json").read_text(encoding="utf-8"))
        assert "config_schema" not in manifest
        card, window, _ = editor
        from drifox_zero.sdk import pool_for

        pool = pool_for(plugin="prompt-enhancer", surface="ui", host=window)
        card._ctx["capabilities"]["ui.settings.open"] = pool["ui.settings.open"]
        card.show()
        click, ready = _servo_checks(card._web_view)
        ready("typeof host !== 'undefined' && !!host && !$('settings').hidden")
        click("$('settings').click()")
        for _ in range(80):
            if card.isHidden():
                break
            QTest.qWait(20)
        assert card.isHidden() and settings._current_tab == key
        page = settings._plugin_tab_pages[key]
        evaluate, wait_for = _servo_checks(page._view)
        wait_for("typeof DOM !== 'undefined' && DOM.list.children.length === 26 && !!DOM.fName.value")
        assert evaluate(
            "['html','body','#root','.prefs','.side','.editor'].every(s => "
            "getComputedStyle(document.querySelector(s)).backgroundColor === 'rgba(0, 0, 0, 0)')"
        )
        for width, height in ((1050, 718), (820, 525), (1050, 718)):
            settings.resize(width, height)
            QTest.qWait(80)
            area = settings._page_widgets[key]
            assert page.isVisible() and page._view.height() > 350
            assert page.model_selector.isVisible()
            assert 0 <= area.viewport().height() - page.height() < 20
            wait_for(f"innerHeight === {page._view.height()} && DOM.bTry.getBoundingClientRect().bottom <= innerHeight")
        page.model_selector.saveFailed.emit("保存失败", "未能保存增强模型", "warning")
        wait_for("DOM.toast.textContent.includes('未能保存增强模型') && DOM.toast.style.display === 'block'")
        assert evaluate(
            "((r) => r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight)"
            "(DOM.toast.getBoundingClientRect())"
        )
        # 点开真实的 Servo 单选弹层，验证菜单和顶部选择器同款，点击后仍能写回。
        x, y = json.loads(evaluate(
            "JSON.stringify((r => [r.right - 10, r.y + r.height / 2])(DOM.gMode.getBoundingClientRect()))"
        ))
        QTest.mouseClick(page._view._view, Qt.LeftButton, pos=QPoint(round(x), round(y)))
        for _ in range(80):
            QTest.qWait(20)
            choices = page._view.findChild(QListWidget, "servoSelectChoices")
            if choices is not None and choices.isVisible():
                break
        assert choices is not None and choices.isVisible() and choices.count() == 3
        assert choices.window().styleSheet() == page.model_selector._pcombo.styleSheet()
        assert choices.verticalScrollBar().maximum() == 0
        QTest.mouseClick(choices.viewport(), Qt.LeftButton, pos=choices.visualItemRect(choices.item(1)).center())
        wait_for("S.execMode === 'serial'")
        lib = pkg.core.AngleLibrary(isolated_utils[0])
        assert lib.prefs()["exec_mode"] == "serial"
        settings._nav_buttons["personal"].click()
        assert not page.isVisible()
        assert lib.update_prefs(exec_mode="parallel")
        settings._nav_buttons[key].click()
        wait_for("DOM.gMode.value === 'parallel'")
    finally:
        settings.close()
        settings.deleteLater()
        qapp.sendPostedEvents(None, QEvent.DeferredDelete)
        QTest.qWait(100)
