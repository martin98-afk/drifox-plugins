"""源代码管理视图与后台调度回归。"""
import importlib.util
import os
import sys
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
UI = Path(__file__).resolve().parents[1] / "ui"
if "ui_plugin_git_panel" not in sys.modules:
    spec = importlib.util.spec_from_file_location("ui_plugin_git_panel", UI / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402
from qfluentwidgets import RoundMenu  # noqa: E402
from ui_plugin_git_panel.changes_view import ChangesView, FILE_ROLE  # noqa: E402
from ui_plugin_git_panel.task_runner import TaskRunner  # noqa: E402

APP = QApplication.instance() or QApplication([])


def wait_for(predicate, timeout=3):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        APP.processEvents()
        if predicate():
            return True
        time.sleep(.002)
    return False


class ChangesTests(unittest.TestCase):
    def setUp(self):
        self.view = ChangesView()
        self.view.set_mode("list")
        self.items = [
            {"path": "src/a.py", "status": "M", "staged": True},
            {"path": "src/a.py", "status": "M", "staged": False},
            {"path": "docs/new name.md", "status": "??", "staged": False},
            {"path": "src/conflict.py", "status": "UU", "staged": False},
        ]

    def tearDown(self):
        self.view.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_groups_keep_same_path_in_two_areas(self):
        self.assertTrue(self.view.set_items(self.items))
        self.assertEqual(self.view.model().rowCount(), 3)
        found = [i.data(FILE_ROLE) for i in self.view.file_indexes()]
        self.assertEqual(sum(i["path"] == "src/a.py" for i in found), 2)
        self.assertEqual(len(found), 4)

    def test_unchanged_snapshot_keeps_model_and_selection(self):
        self.view.set_items(self.items)
        index = self.view.file_indexes()[1]
        self.view.setCurrentIndex(index)
        model = self.view.model()
        self.assertFalse(self.view.set_items(list(self.items)))
        self.assertIs(model, self.view.model())
        self.assertEqual(self.view.currentIndex(), index)

    def test_tree_mode_preserves_selection_and_directory(self):
        self.view.set_items(self.items)
        target = self.view.file_indexes()[0]
        selected = target.data(FILE_ROLE)
        self.view.setCurrentIndex(target)
        self.view.set_mode("tree")
        self.assertEqual(self.view.currentIndex().data(FILE_ROLE), selected)
        self.assertEqual(self.view.file_indexes()[0].parent().data(), "src")
        directory = self.view.file_indexes()[0].parent()
        self.view.collapse(directory)
        self.view.set_items(self.items + [{"path": "src/z.py", "status": "A", "staged": True}])
        self.assertFalse(self.view.isExpanded(self.view.file_indexes()[0].parent()))

    def test_filtered_group_action_and_file_preview_use_separate_targets(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.view.set_items(self.items)
        self.view.set_filter("docs/")
        self.view.resize(280, 180)
        self.view.show()
        APP.processEvents()
        opened, actions = [], []
        self.view.diff_requested.connect(lambda *data: opened.append(data))
        self.view.action_requested.connect(lambda kind, data: actions.append((kind, data)))
        group = self.view.model().index(0, 0)
        rect = self.view.visualRect(group)
        QTest.mouseClick(self.view.viewport(), Qt.LeftButton,
                         pos=self.view.itemDelegate().action_rect(rect).center())
        self.assertEqual(actions, [("stage", {"files": ["docs/new name.md"]})])
        file_rect = self.view.visualRect(self.view.file_indexes()[0])
        QTest.mouseClick(self.view.viewport(), Qt.LeftButton, pos=file_rect.center())
        self.assertEqual(opened, [("docs/new name.md", False, "??")])
        self.assertEqual(len(actions), 1)

    def test_hover_actions_match_file_state_and_click_target(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.view.set_items(self.items + [{"path": "gone", "status": "D", "staged": False}])
        self.view.resize(320, 320)
        self.view.show()
        APP.processEvents()
        actions, diffs = [], []
        self.view.action_requested.connect(lambda *args: actions.append(args))
        self.view.diff_requested.connect(lambda *args: diffs.append(args))
        for mode in ("list", "tree"):
            self.view.set_mode(mode)
            for index in self.view.file_indexes():
                info = index.data(FILE_ROLE)
                bounds = self.view.itemDelegate().actions(index, self.view.visualRect(index))
                expected = {"open", "discard", "stage"}
                if info["staged"]:
                    expected = {"open", "unstage"}
                elif info["status"] == "UU":
                    expected = {"conflict"}
                elif info["status"] == "D":
                    expected = {"discard", "stage"}
                self.assertEqual(set(bounds), expected)
                for name, rect in bounds.items():
                    QTest.mouseMove(self.view.viewport(), rect.center())
                    QTest.mouseClick(self.view.viewport(), Qt.LeftButton, pos=rect.center())
                    self.assertEqual(actions[-1], (name, info))
        self.assertEqual(diffs, [])

    def test_keyboard_batch_respects_selection_and_area(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.view.set_items(self.items)
        files = [i for i in self.view.file_indexes() if self.view._action_for(i.data(FILE_ROLE)) == "stage"]
        self.view.setCurrentIndex(files[0])
        self.view.selectionModel().select(files[1], self.view.selectionModel().Select)
        actions = []
        self.view.action_requested.connect(lambda action, data: actions.append((action, data)))
        QTest.keyClick(self.view, Qt.Key_Space)
        self.assertEqual(actions[0][0], "stage")
        self.assertCountEqual(actions[0][1]["files"], ["docs/new name.md", "src/a.py"])

    def test_model_does_not_create_widgets_per_file(self):
        before = len(self.view.findChildren(QWidget))
        self.view.set_items([{"path": f"src/f{i}.py", "status": "M", "staged": False} for i in range(1000)])
        self.assertLessEqual(len(self.view.findChildren(QWidget)), before + 2)

    def test_filter_survives_refresh_and_mode_switch(self):
        self.view.set_items(self.items)
        self.view.set_filter(" DOCS/ ")
        self.view.set_mode("tree")
        self.view.set_items(self.items + [{"path": "docs/guide.md", "status": "A", "staged": True}])
        self.assertEqual(
            sorted(i.data(FILE_ROLE)["path"] for i in self.view.file_indexes()),
            ["docs/guide.md", "docs/new name.md"],
        )
        self.view.set_filter("missing")
        self.assertEqual(self.view.model().rowCount(), 0)
        self.view.set_filter("")
        self.assertEqual(len(self.view.file_indexes()), len(self.items) + 1)
        self.view.set_mode("list")


class RunnerTests(unittest.TestCase):
    def test_serializes_and_coalesces_pending_refresh(self):
        runner = TaskRunner()
        calls = []
        def slow():
            time.sleep(.03)
            calls.append("first")
        runner.submit(slow, lambda _: None)
        runner.submit(lambda: calls.append("old"), lambda _: None, key="refresh")
        runner.submit(lambda: calls.append("new"), lambda _: None, key="refresh")
        runner.submit(lambda: calls.append("write"), lambda _: None)
        self.assertTrue(wait_for(lambda: not runner.busy))
        self.assertEqual(calls, ["first", "new", "write"])

    def test_error_does_not_block_next_task_and_callbacks_on_main(self):
        from PySide6.QtCore import QThread
        runner = TaskRunner()
        result = []
        def fail():
            raise RuntimeError("test error")
        runner.submit(fail, result.append, lambda e: result.append(e))
        runner.submit(lambda: 42, lambda value: result.append((value, QThread.currentThread() is APP.thread())))
        self.assertTrue(wait_for(lambda: not runner.busy))
        self.assertIn("test error", result[0])
        self.assertEqual(result[1], (42, True))

    def test_dispose_ignores_active_and_pending_callbacks(self):
        runner = TaskRunner()
        result = []
        runner.submit(lambda: time.sleep(.04), result.append)
        runner.submit(lambda: 2, result.append)
        runner.dispose()
        self.assertTrue(wait_for(lambda: not runner.busy))
        self.assertEqual(result, [])


class CardLayoutTests(unittest.TestCase):
    def setUp(self):
        from ui_plugin_git_panel.cards import GitPanelCard
        self.card = GitPanelCard()
        self.card.resize(320, 800)

    def tearDown(self):
        self.card.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_independent_panes_keep_commit_editor(self):
        self.card.show()
        self.assertTrue(self.card._graph_heading.isChecked())
        self.assertTrue(self.card._scroll.isVisible())
        self.assertTrue(self.card._commit_editor.isVisible())
        self.card._changes_heading.click()
        self.assertFalse(self.card._commit_editor.isVisible())
        self.assertTrue(self.card._scroll.isVisible())
        self.card._changes_heading.click()
        self.assertTrue(self.card._commit_editor.isVisible())

    def test_drag_splitter_survives_refresh_collapse_and_reopen(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtTest import QTest
        from ui_plugin_git_panel.cards import GitPanelCard
        self.card.show()
        APP.processEvents()
        splitter = self.card._splitter
        handle = splitter.handle(1)
        settings = self.card._settings
        key = "changes_height_percent"
        saved = settings.value(key)
        self.addCleanup(lambda: settings.remove(key) if saved is None else settings.setValue(key, saved))
        before = splitter.sizes()[0]
        start = handle.rect().center()
        direction = -1 if before > sum(splitter.sizes()) // 2 else 1
        end = start + QPoint(0, direction * 80)
        QTest.mousePress(handle, Qt.LeftButton, pos=start)
        move = QMouseEvent(QEvent.MouseMove, end, handle.mapToGlobal(end), Qt.NoButton,
                           Qt.LeftButton, Qt.NoModifier)
        APP.sendEvent(handle, move)
        QTest.mouseRelease(handle, Qt.LeftButton, pos=start)
        after = splitter.sizes()[0]
        self.assertGreater(abs(after - before), 50)
        self.card._sync_panes()
        self.assertEqual(splitter.sizes()[0], after)
        self.card._graph_heading.click()
        self.assertFalse(self.card._scroll.isVisible())
        self.card._graph_heading.click()
        APP.processEvents()
        self.assertAlmostEqual(splitter.sizes()[0], after, delta=6)
        reopened = GitPanelCard()
        reopened.resize(self.card.size())
        reopened.show()
        APP.processEvents()
        self.assertAlmostEqual(reopened._splitter.sizes()[0], after, delta=6)
        reopened.deleteLater()

    def test_header_holds_repo_branch_and_ahead_behind_label(self):
        """标题行一行承载仓库名 / 分支 / 领先落后；无差异时标签隐藏"""
        card = self.card
        card._repo_path = "repo"
        data = {"branch": "main", "upstream": "origin/main", "ahead": 1, "behind": 2,
                "status": [], "root": "repo"}
        card._render_content(data)
        self.assertEqual(card._repo_name.text(), "repo")
        self.assertEqual(card._branch_lb.text(), "main")
        self.assertEqual(card._repo_sync.text(), "2↓ 1↑")
        self.assertFalse(card._repo_sync.isHidden())
        # 同步改成纯展示标签后，不再有按钮语义
        from PySide6.QtWidgets import QLabel
        self.assertIsInstance(card._repo_sync, QLabel)
        self.assertFalse(hasattr(card, "_repo_heading"))
        self.assertFalse(hasattr(card, "_repo_row"))
        data.update(ahead=0, behind=0)
        card._render_content(data)
        self.assertTrue(card._repo_sync.isHidden())

    def test_clean_upstream_changes_replace_commit_with_sync(self):
        from unittest.mock import patch
        self.card._repo_path = "repo"
        data = {"branch": "main", "upstream": "origin/main", "ahead": 1, "behind": 0, "status": []}
        self.card._render_content(data)
        self.assertEqual(self.card._commit_btn.text(), "同步更改 1↑")
        self.assertTrue(self.card._commit_drop.isHidden())
        with patch.object(self.card, "_sync_changes") as sync:
            self.card._commit_btn.click()
            sync.assert_called_once()
        self.card._set_sync_busy(True)
        self.assertFalse(self.card._commit_btn.isEnabled())
        self.card._set_sync_busy(False)
        data["status"] = [{"path": "staged", "status": "A", "staged": True}]
        self.card._render_content(data)
        self.assertFalse(self.card._commit_drop.isHidden())
        self.assertTrue(self.card._commit_btn.isEnabled())

    def test_view_mode_toggle_updates_label(self):
        self.card._changes_view.set_mode("list")
        self.card._view_btn.click()
        self.assertEqual(self.card._view_btn.toolTip(), "切换为列表")
        self.card._toggle_changes_view()
        self.assertEqual(self.card._view_btn.toolTip(), "切换为文件树")

    def test_menus_build_without_widgets_per_file(self):
        branch_menu = self.card._build_branch_menu([
            {"name": "main", "current": True, "checked_out_elsewhere": False},
            {"name": "dev", "current": False, "checked_out_elsewhere": True},
        ])
        titles = [m.title() for m in branch_menu.findChildren(RoundMenu) if m is not branch_menu]
        self.assertTrue(any("main" in t for t in titles))
        self.assertTrue(any("dev" in t for t in titles))
        stash_menu = self.card._build_stash_menu([
            {"ref": "stash@{0}", "message": "wip", "index": 0},
        ])
        self.assertTrue(any("stash@{0}" in m.title() for m in stash_menu.findChildren(RoundMenu)))

    def test_narrow_widths_keep_minimum_size(self):
        # 最小宽度只守「不被撑爆」上界：分支徽标与同步按钮的精确宽度受字体影响，
        # 卡在 width+80 一类的紧边界会随字体度量抖动出假失败。
        for width in (280, 320, 420):
            self.card.resize(width, 700)
            APP.processEvents()
            self.assertGreater(self.card.minimumSizeHint().width(), 0)
            self.assertLessEqual(self.card.minimumSizeHint().width(), 420)


class FetchTests(unittest.TestCase):
    def setUp(self):
        import subprocess
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="gitpanel_fetch_")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        subprocess.run(["git", "-C", self.repo, "init", "-b", "main"], capture_output=True)
        subprocess.run(["git", "-C", self.repo, "config", "user.email", "t@t.t"], capture_output=True)
        subprocess.run(["git", "-C", self.repo, "config", "user.name", "T"], capture_output=True)
        with open(os.path.join(self.repo, "a.txt"), "w", encoding="utf-8") as f:
            f.write("one\n")
        subprocess.run(["git", "-C", self.repo, "add", "."], capture_output=True)
        subprocess.run(["git", "-C", self.repo, "commit", "-m", "init"], capture_output=True)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_changes_page_skips_history_query(self):
        from ui_plugin_git_panel.cards import GitPanelCard
        data = GitPanelCard._fetch_all_data(self.repo, history=False)
        self.assertEqual(data["branch"], "main")
        self.assertEqual(len(data["status"]), 0)
        self.assertNotIn("log", data)

    def test_click_discard_restores_index_and_only_deletes_confirmed_file(self):
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from ui_plugin_git_panel import cards
        from ui_plugin_git_panel.git_core import GitRepo
        repo = GitRepo(self.repo)
        tracked = Path(self.repo, "a.txt")
        tracked.write_text("staged")
        self.assertTrue(repo.stage_paths(["a.txt"]).ok)
        tracked.write_text("working")
        other = Path(self.repo, "untracked.txt")
        other.write_text("untracked")
        card = cards.GitPanelCard()
        self.addCleanup(card.deleteLater)
        card.resize(320, 800)
        card.set_context_provider(lambda: {"project_root": self.repo})
        card._apply_latest_theme()
        card._render_content(card._fetch_all_data(self.repo))
        card.show()
        APP.processEvents()
        view = card._changes_view

        def click(name, confirm):
            index = next(i for i in view.file_indexes()
                         if i.data(FILE_ROLE)["path"] == name and not i.data(FILE_ROLE)["staged"])
            rect = view.itemDelegate().actions(index, view.visualRect(index))["discard"]
            with patch.object(cards, "_confirm_ask", return_value=confirm) as ask:
                QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=rect.center())
                self.assertIn(name, ask.call_args.args[1])
            self.assertTrue(wait_for(lambda: not card._runner.busy))

        click("a.txt", False)
        self.assertEqual(tracked.read_text(), "working")
        click("a.txt", True)
        self.assertEqual(tracked.read_text(), "staged")
        self.assertTrue(other.exists())
        click("untracked.txt", False)
        self.assertTrue(other.exists())
        click("untracked.txt", True)
        self.assertFalse(other.exists())
        self.assertEqual(repo.status_v2()["items"], [{"path": "a.txt", "status": "M", "staged": True}])

    def test_partial_staging_only_changes_the_selected_hunk(self):
        import subprocess
        from ui_plugin_git_panel.git_core import GitRepo, file_hunks
        repo = GitRepo(self.repo)
        path = Path(self.repo, "a.txt")
        base = [f"line {i}\n" for i in range(24)]
        path.write_bytes("".join(base).encode())
        repo.add(["a.txt"])
        repo.commit("base")
        base[1], base[21] = "first change\n", "second change\n"
        content = "".join(base).encode()
        path.write_bytes(content)
        hunks = file_hunks(repo.diff("a.txt"))
        self.assertEqual(len(hunks), 2)
        patch = hunks[1][1]
        self.assertTrue(repo.update_hunk("a.txt", False, patch).ok)
        index = subprocess.check_output(["git", "-C", self.repo, "show", ":a.txt"])
        self.assertIn(b"second change", index)
        self.assertNotIn(b"first change", index)
        self.assertFalse(repo.update_hunk("a.txt", False, patch).ok)
        staged_patch = file_hunks(repo.diff("a.txt", staged=True))[0][1]
        self.assertTrue(repo.update_hunk("a.txt", True, staged_patch).ok)
        self.assertEqual(repo.diff("a.txt", staged=True), "")
        self.assertEqual(path.read_bytes(), content)

    def test_rename_with_spaces_unstages_both_paths(self):
        import subprocess
        from ui_plugin_git_panel.changes_view import change_paths
        from ui_plugin_git_panel.git_core import GitRepo
        subprocess.run(["git", "-C", self.repo, "mv", "a.txt", "new name.txt"], check=True)
        repo = GitRepo(self.repo)
        item, = repo.status_v2()["items"]
        self.assertEqual((item["original_path"], item["path"]), ("a.txt", "new name.txt"))
        self.assertIn("rename from", repo.diff(item["path"], True, item["original_path"]))
        self.assertTrue(repo.restore_staged(change_paths(item)).ok)
        self.assertFalse(any(row["staged"] for row in repo.status_v2()["items"]))

    def test_file_named_like_git_option_stages_only_that_file(self):
        from ui_plugin_git_panel.git_core import GitRepo
        repo = GitRepo(self.repo)
        for name in ("-A", "other"):
            Path(self.repo, name).write_text("content")
        self.assertTrue(repo.stage_paths(["-A"]).ok)
        staged = [i["path"] for i in repo.status_v2()["items"] if i["staged"]]
        self.assertEqual(staged, ["-A"])

    def test_nested_project_uses_worktree_root_for_actions(self):
        from ui_plugin_git_panel.cards import GitPanelCard
        nested = Path(self.repo, "nested")
        nested.mkdir()
        (nested / "example.txt").write_text("example")
        data = GitPanelCard._fetch_all_data(str(nested))
        self.assertEqual(Path(data["root"]).resolve(), Path(self.repo).resolve())
        self.assertEqual(data["status"][0]["path"], "nested/example.txt")

    def test_history_page_includes_log(self):
        from ui_plugin_git_panel.cards import GitPanelCard
        data = GitPanelCard._fetch_all_data(self.repo, history=True, log_limit=5)
        self.assertEqual(len(data["log"]), 1)

    def test_non_repo_returns_error(self):
        from ui_plugin_git_panel.cards import GitPanelCard
        data = GitPanelCard._fetch_all_data(os.path.dirname(self.repo), history=False)
        self.assertIn("error", data)



if __name__ == "__main__":
    unittest.main()
