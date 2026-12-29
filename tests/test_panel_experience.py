"""宿主 Qt 的列表筛选和错误恢复，使用模拟任务和临时设置。"""

import importlib
from pathlib import Path
from unittest.mock import Mock

import pytest

pytest.importorskip("plugins.qt_frontend")
pytest.importorskip("plugins.cli.plugin_contracts")
pytest.importorskip("PyQt5.QtWidgets")

from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication


@pytest.fixture
def app(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "plugins"))
    return QApplication.instance() or QApplication([])


def select_row(combo, index):
    QTest.mouseClick(combo, Qt.LeftButton)
    QTest.qWait(50)
    view = combo.view()
    assert view.isVisible()
    point = view.visualRect(view.model().index(index, 0)).center()
    QTest.mouseMove(view.viewport(), point)
    QTest.qWait(35)
    QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=point)
    assert combo.currentIndex() == index and not view.isVisible()


def test_download_filter_survives_updates_and_reordering(app, monkeypatch):
    module = importlib.import_module("downloader.ui.card")
    items = [
        dict(id="1", title="演示.zip", kind="url", status="running", percent=17),
        dict(id="2", title="资料.pdf", kind="url", status="failed", error="timeout"),
    ]
    monkeypatch.setattr(module.engine, "summary", lambda **kw: dict(items=items))
    panel = module.DownloaderCard()
    try:
        panel.resize(470, 450)
        panel.show()
        panel.tick()
        select_row(panel._scope, 2)
        QTest.keyClicks(panel._search, "PDF timeout")
        target = panel._rows["2"]
        assert target.isVisible() and not panel._rows["1"].isVisible()
        items.reverse()
        panel.tick()
        assert panel._list.itemAt(0).widget() is target
        items[0] = dict(items[0], status="done", error="")
        panel.tick()
        assert panel._empty.isVisible() and panel._scope.currentData() == "failed"
        panel._search.clear()
        select_row(panel._scope, 3)
        assert target.isVisible() and not panel._empty.isVisible()
        from threading import Thread

        result = Thread(target=module.engine._notify, args=("下载完成", "资料.pdf"))
        result.start()
        result.join()
        module.engine._notify("下载失败", "超时", "error")
        panel.tick()
        assert "下载失败" in panel._tip.text() and "资料.pdf" in panel._tip.toolTip()
        panel.hide()
        panel.show()
        assert "下载失败" not in panel._tip.text()
        items.clear()
        panel.tick()
        assert not panel._rows and "暂无" in panel._empty.text()
    finally:
        panel.close()


def test_cron_error_to_recovered(app, monkeypatch):
    module = importlib.import_module("cron-tasks.ui.cards")
    controller = importlib.import_module("cron-tasks.ui.controller").CronTasksController
    mock = Mock()
    first = module.CronJob(
        id="1", label="周会", type="cron", schedule="0 9 * * 1", agent="review"
    )
    second = module.CronJob(
        id="2",
        label="日报",
        type="every",
        schedule=40,
        last_status="error",
        last_error="timeout",
        workdir="/demo",
    )
    mock.scheduler.get_jobs.return_value = [first, second]
    mock.scheduler.is_running_job.return_value = False
    monkeypatch.setattr(controller, "get_instance", staticmethod(lambda: mock))
    panel = module.CronTasksCard()
    try:
        panel.resize(509, 655)
        panel.show()
        panel.refresh_jobs()
        select_row(panel._scope, 4)
        QTest.keyClicks(panel._search, "demo timeout")
        assert "1 / 2" in panel._subtitle.text()
        assert "timeout" in panel._rows["2"]._time_label.text()
        assert not panel._rows["1"].isVisible()
        second.last_status = "success"
        second.last_error = ""
        panel.refresh_jobs()
        assert panel._empty_label.isVisible()
        panel._search.clear()
        select_row(panel._scope, 0)
        assert "timeout" not in panel._rows["2"]._time_label.text()
        assert all(row.isVisible() for row in panel._rows.values())
        mock.scheduler.start.assert_not_called()
        from types import SimpleNamespace

        source = SimpleNamespace(_card=panel, _bound_cards=())
        for text in ("已创建", "已更新"):
            controller._on_notify(source, "定时任务", text)
        QTest.qWait(280)
        assert panel._notice.parentWidget() is panel
        assert panel._notice.contentLabel.text() == "已更新"
        assert panel.notification_area().contains(panel._notice.geometry())
        panel.hide()
        assert panel._notice is None
    finally:
        panel.close()


def test_cron_notices_follow_clicks_in_two_windows(app, monkeypatch):
    import weakref

    module = importlib.import_module("cron-tasks.ui.cards")
    controller = importlib.import_module("cron-tasks.ui.controller").CronTasksController
    ctrl = controller.__new__(controller)
    ctrl._bound_cards = weakref.WeakSet()
    ctrl._card = None
    ctrl._started = True
    ctrl.scheduler = Mock()
    ctrl.scheduler.get_jobs.return_value = [
        module.CronJob(id="1", label="周会", type="every", schedule=60)
    ]
    ctrl.scheduler.is_running_job.return_value = False
    monkeypatch.setattr(controller, "get_instance", staticmethod(lambda: ctrl))
    left, right = module.CronTasksCard(), module.CronTasksCard()
    try:
        for panel in (left, right):
            panel.resize(502, 648)
            panel.show()
        QTest.qWait(120)
        for active, other in ((left, right), (right, left), (left, right)):
            QTest.mouseClick(active._rows["1"]._run_btn, Qt.LeftButton)
            QTest.qWait(250)
            assert active._notice.parentWidget() is active
            assert "立即执行" in active._notice.contentLabel.text()
            assert active.notification_area().contains(active._notice.geometry())
            assert other._notice is None
            active._notice.close()
        assert ctrl.scheduler.run_now.call_count == 3
        ctrl.scheduler.start.assert_not_called()
        left.hide()
        ctrl._on_notify("定时任务", "已完成")
        assert right._notice.parentWidget() is right
    finally:
        for panel in (left, right):
            panel.close()
            panel.deleteLater()


def test_git_path_after_rename_and_status(app):
    view = importlib.import_module("git-panel.ui.changes_view")
    change = {"path": "docs/说明.md", "original_path": "README.md", "status": "R"}
    assert view._matches_change(change, "staged", ["状态:已暂存", "readme", "说明"])
    assert not view._matches_change(change, "changes", ["状态:已暂存"])
    assert not view._matches_change(change, "staged", ["readme", ".py"])


def test_diagnostics_budget_duplicate_and_unknown_flag(app, tmp_path, monkeypatch):
    module = importlib.import_module("diagnostics-pack.ui.command_export")
    host = importlib.import_module("drifox_diag_pack.host_env")
    monkeypatch.setattr(host, "resolve_data_dir", lambda surface: tmp_path)
    monkeypatch.setattr(module, "_notify", Mock())
    monkeypatch.setattr(module, "_RECEIVERS", [])
    export = Mock()
    monkeypatch.setattr(module, "start_export", export)
    module.run("--typo")
    export.assert_not_called()
    module.run("--light")
    module.run("--open")
    export.assert_called_once()
    options = export.call_args.kwargs["options"]
    assert options["max_mb"] == 10 and not options["include_crash_dumps"]
    assert module.load_settings(tmp_path)["max_mb"] > 10
    module._RECEIVERS.clear()


def test_git_notices_stay_in_card_on_resize_and_hide(app):
    from PyQt5.QtCore import QPoint, QRect
    from PyQt5.QtWidgets import QWidget
    from drifox_zero.sdk import InfoBar

    module = importlib.import_module("git-panel.ui.cards")
    host = QWidget()
    host.resize(1040, 800)
    card = module.GitPanelCard(host)
    card.setGeometry(370, 40, 590, 685)
    try:
        host.show()
        QTest.qWait(120)
        for args in [
            ("info", "请先暂存", "输入区保留原稿"),
            ("info", "请先暂存", "输入区保留原稿"),
            ("error", "提交失败", "已保留原有修改，请检查路径。"),
        ]:
            card._show_info_bar(*args)
        QTest.qWait(320)
        assert card._info_bar_layout.count() == 2
        for width in (590, 397, 630):
            card.resize(width, 685)
            QTest.qWait(210)
            bars = [bar for bar in host.findChildren(InfoBar) if bar.isVisible()]
            assert len(bars) == 2
            assert not bars[0].geometry().intersects(bars[1].geometry())
            editor = card._commit_input
            reserved = QRect(editor.mapTo(card, QPoint()), editor.size())
            for bar in bars:
                assert bar.parentWidget() is card
                assert card.notification_area().contains(bar.geometry())
                assert not reserved.intersects(bar.geometry())
        card.hide()
        card._show_info_bar("success", "后台完成")
        card.show()
        QTest.qWait(90)
        assert not card._info_bar_layout.count()
        assert not [bar for bar in host.findChildren(InfoBar) if bar.isVisible()]
    finally:
        host.close()
        host.deleteLater()
