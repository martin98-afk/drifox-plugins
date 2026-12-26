# -*- coding: utf-8 -*-
"""提示词优化工坊核心逻辑与 Qt offscreen 单测。

跑法（在插件仓库根目录）：
    QT_QPA_PLATFORM=offscreen python -m pytest plugins/prompt-enhancer/tests -q
（需要 PYTHONPATH 指向宿主根目录以 import app.plugins.*）

安全纪律：本文件所有测试一律用 MonkeStorage 替身替换掉 PluginConfigStore / 文件缓存，
绝不读、绝不写用户系统真实运行的 config.json 或 plugin_data！
"""
from __future__ import annotations

import os
import sys
import time
import types
from pathlib import Path

import json
import pytest

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
HOST_ROOT = Path(os.environ.get("DRIFOX_HOST_ROOT") or "/Users/dingma/work/DriFox/DriFox")

# 让 plugin 目录能以 pe_test 包名导入（不触发 __init__.py 里 registry 注册界面）
_PKG_NAME = "_pe_test_pkg"

if str(HOST_ROOT) not in sys.path and os.path.isdir(str(HOST_ROOT)):
    sys.path.insert(0, str(HOST_ROOT))

pytest.importorskip("PyQt5")
# 必须在 import QtWidgets 前钉死 offscreen
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from loguru import logger as _loguru
    _loguru.remove()
except Exception:
    pass

from PyQt5.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(scope="session")
def pkg(qapp):
    if _PKG_NAME in sys.modules:
        return sys.modules[_PKG_NAME]
    # import 真 __init__ 前先别注册界面：这里用正常 module spec 一个非 __main__ 包使相对导入生效
    # ui/__init__.py 本身只定义函数不在导入期调用 registry 方法（安全）
    import importlib.util

    init_path = PLUGIN_ROOT / "ui" / "__init__.py"
    spec = importlib.util.spec_from_file_location(_PKG_NAME, str(init_path), submodule_search_locations=[str(PLUGIN_ROOT / "ui")])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_PKG_NAME] = mod
    spec.loader.exec_module(mod)
    import importlib
    for sub in ("core", "runner", "yimoyiyang", "workshop", "settings_ui"):
        importlib.import_module(f"{_PKG_NAME}.{sub}")
    return mod


class MemoryStore:
    """模拟 PluginConfigStore：对 schema fields str() 强转，未声明键原封不动，写空串视为删除。"""

    def __init__(self, initial=None, schema_fields=None):
        self.raw = dict(initial or {})
        self._schema_fields = set(schema_fields or ())

    def get(self, plugin_name: str, key: str, default=None):
        v = self.raw.get(key)
        if v in (None, ""):
            return default
        if key in self._schema_fields:
            return str(v)
        return v

    def set_values(self, plugin_name, values):
        for k, v in values.items():
            if v == "" or v is None:
                self.raw.pop(k, None)
            else:
                self.raw[k] = str(v) if k in self._schema_fields else v
        return True

    def get_path_raw(self):
        return dict(self.raw)


# ─────────────────────────────────────────────────────────────────
# 1. 角度数据层与持久化
# ─────────────────────────────────────────────────────────────────


def test_builtin_library_loads_26_liner(pkg):
    core = sys.modules[_PKG_NAME + ".core"]
    lib_data = core.load_builtin_library()
    assert len(lib_data["angles"]) == 26
    assert len(lib_data["categories"]) == 8  # 3D/网页/游戏/文学/音乐/推理/交付加固/custom
    ids = [a["id"] for a in lib_data["angles"]]
    assert len(set(ids)) == 26
    for a in lib_data["angles"]:
        assert a["builtin"] is True
        assert len(a["prompt"]) > 200  # 每条都有完整提示词而非一句名字
        assert a["source"]["url"].startswith("https://gallery.arenaofbias.icu/"), a["source"]


def test_overrides_vs_custom_and_reset(pkg):
    core = sys.modules[_PKG_NAME + ".core"]
    st = MemoryStore(schema_fields=["enhance_prompt"])  # 故意模拟真实 schema str() 强转
    lib = core.AngleLibrary(st)

    # 改内置 prompt（覆盖 override 存储）不污染内置 JSON
    ok = lib.update_angle("scene-composition", {"prompt": "我自己改过的内置提示词", "enabled": False, "default_selected": True})
    assert ok
    got = lib.get_angle("scene-composition")
    assert got["prompt"] == "我自己改过的内置提示词"
    assert got["builtin"] is True
    assert lib.get_angle("scene-composition")["enabled"] is False
    assert "scene-composition" not in [a["id"] for a in lib.enabled_angles()]
    # 持久化 blob 读回仍是 dict/list 类型而不是 str
    raw_state = st.get_path_raw()[core.STATE_KEY]
    assert isinstance(raw_state, dict)
    assert isinstance(raw_state["angle_overrides"], dict)

    # 新建与复制自定义角度
    c = lib.create_angle("我的秘密武器", "先问你三个问题，再写提示词", category="custom", tagline="先问后写")
    assert c["id"] != "scene-composition"
    dup = lib.copy_angle(c["id"])
    assert dup and dup["id"] != c["id"]
    lib.delete_angle(c["id"])
    assert lib.get_angle(c["id"]) is None
    assert lib.delete_angle(c["id"]) is False  # 不存在不幂等误报成功

    # 恢复单条只还原内置，不动自定义
    lib.reset_angle("scene-composition")
    assert "内置提示词" not in lib.get_angle("scene-composition")["prompt"]
    assert lib.get_angle("scene-composition")["enabled"] is True
    assert lib.get_angle(dup["id"])["prompt"] == "先问你三个问题，再写提示词"


def test_legacy_enhance_prompt_migration(pkg):
    core = sys.modules[_PKG_NAME + ".core"]
    legacy_str = "我的祖传指令：加 emoji 加 100 个"
    st = MemoryStore(initial={"enhance_prompt": legacy_str}, schema_fields=["enhance_prompt"])
    lib = core.AngleLibrary(st)
    customs = [a for a in lib.all_angles() if not a.get("builtin")]
    assert any("我的经典增强" in a["name"] and a["prompt"] == legacy_str for a in customs)
    # 再次实例化不重复迁移
    lib2 = core.AngleLibrary(st)
    customs2 = [a for a in lib2.all_angles() if not a.get("builtin")]
    assert len([a for a in customs2 if a["prompt"] == legacy_str]) == 1

    # 未改过默认的用户不生成迁移项
    st_clean = MemoryStore(initial={"enhance_prompt": core.LEGACY_DEFAULT_PROMPT}, schema_fields=["enhance_prompt"])
    lib_clean = core.AngleLibrary(st_clean)
    assert len([a for a in lib_clean.all_angles() if not a.get("builtin")]) == 0


def test_compose_prompt_and_clean_output(pkg):
    core = sys.modules[_PKG_NAME + ".core"]
    runner = sys.modules[_PKG_NAME + ".runner"]

    a1 = {"name": "甲角度", "prompt": "内容甲"}
    a2 = {"name": "乙角度", "prompt": "内容乙"}
    s = core.compose_system_prompt([a1, a2], global_rules="只输出正文", extra_requirement="短一点")
    assert s.index("只输出正文") < s.index("内容甲") < s.index("内容乙")
    assert "甲角度" in s and "乙角度" in s and "短一点" in s

    dirty = "<think>我先想一想</think>\n```text\n你是一个角色\n  子代码:\n    ```python\n    pass\n    ```\n第二行\n```\n"
    cleaned = runner.clean_model_output(dirty)
    assert "<think>" not in cleaned
    assert not cleaned.startswith("```")
    assert "你是一个角色" in cleaned and "```python" in cleaned  # 内部围栏必须留住

    assert runner.build_enhance_model_config({"最大Token": 2048, "最大输出": 2048})["最大输出"] == 16384
    assert runner.build_enhance_model_config({}, output_tokens=32768)["最大输出"] == 32768
    # 不带残英文 max_tokens 混发脏参数：
    assert "max_tokens" not in runner.build_enhance_model_config({"max_tokens": 999, "最大输出": 2048})


def test_import_export_and_categories(pkg):
    core = sys.modules[_PKG_NAME + ".core"]
    st = MemoryStore()
    lib = core.AngleLibrary(st)
    lib.create_category("公文汇报")
    a = None
    cat_obj = lib.create_category("公文格式参考")
    obj = core.load_builtin_library()  # safe
    c_obj = lib.create_angle("公文精修术", "不要带可爱语气", category=cat_obj["id"])
    bundle = lib.export_bundle()

    st2 = MemoryStore()
    lib2 = core.AngleLibrary(st2)
    ok, msg = lib2.import_bundle(bundle)
    assert ok, msg
    found = [x for x in lib2.all_angles() if x["name"] == "公文精修术"]
    assert len(found) == 1
    lib2.delete_category(cat_obj["id"])
    assert lib2.get_angle(found[0]["id"])["category"] == "custom"
    break_me = lib.import_bundle({"hello": "world"})
    assert break_me[0] is False


# ─────────────────────────────────────────────────────────────────
# 2. 亿模亿样 URL 与搜索结果规范化
# ─────────────────────────────────────────────────────────────────


def test_yimoyiyang_url_and_search(pkg):
    ym = sys.modules[_PKG_NAME + ".yimoyiyang"]
    q = ym.normalize_catalog(
        {
            "catalogDigest": "d1",
            "questions": [
                {"id": "q-abc123", "title": "不说爱的告白", "category": "文学", "prompt": "写告白禁词心", "domains": ["文学艺术"]},
                {"id": "mini-1", "title": "微缩便利店", "category": "建模", "prompt": "撕漫便利店小景", "promptVariants": [{"id": "short", "label": "短提示词", "prompt": "微缩"}]},
            ],
        }
    )
    assert q["question_count"] == 2
    assert q["questions"][0]["url"] == "https://gallery.arenaofbias.icu/#/q-abc123"
    assert q["questions"][1]["url"] == "https://gallery.arenaofbias.icu/#/mini-1"


# ─────────────────────────────────────────────────────────────────
# 3. 执行器模式 + 取消
# ─────────────────────────────────────────────────────────────────


class _FakeChatResult:
    def __init__(self, text="", error=None, cancelled=False, timed_out=False):
        self.text = text
        self.error = error
        self.cancelled = cancelled
        self.timed_out = timed_out


def test_runner_merge_serial_parallel_and_cancel(qapp, pkg):
    from PyQt5.QtCore import QEventLoop

    runner = sys.modules[_PKG_NAME + ".runner"]
    calls = []

    def factory(cfg):
        class FakeSession:
            def __init__(self):
                self.cancel_invoked = False

            def turn(self, system=None, user=None, tools=None, timeout=None):
                calls.append((system, user))
                if "BLOCK_ME" in (user or ""):
                    # 模拟外部/内部取消铁律：如果外部调了 cancel 需要即时返回 cancelled=True，这里用休眠检测自我取消实现桥
                    deadline = time.time() + 2.0
                    while time.time() < deadline:
                        if self.cancel_invoked:
                            return _FakeChatResult(cancelled=True)
                        time.sleep(0.02)
                    return _FakeChatResult(text="done")
                if "FIRST_STEP" in system:
                    return _FakeChatResult('拔出原文，改写如下：```\n第一段输出\n```')
                if "SECOND_STEP" in system:
                    return _FakeChatResult('<think>思考</think>' + user + "【二棒完成】")
                return _FakeChatResult(f"[out]{user}")

            def cancel(self):
                self.cancel_invoked = True

            def cleanup(self):
                pass

        return FakeSession()

    _S_SYS_1 = "FIRST_STEP 指令"
    _S_SYS_2 = "SECOND_STEP 指令"
    angles_merge = [{"id": "a1", "name": "甲", "prompt": "合成简化要求"}]
    work_merge = runner.WorkshopRun("merge", angles_merge, "原始草稿", {"模型": "m"}, factory, global_rules="全局规则")
    done1 = []

    work_merge.bridge.finished.connect(lambda r, e, c, ms: done1.append((r, e, c)))
    # 直接在测试线程跑 run()（内部 turn 才开 daemon 子线程）
    work_merge.run()
    qapp.processEvents()
    assert len(done1) == 1
    assert done1[0][1] == "" and not done1[0][2]
    assert len(done1[0][0]) == 1
    slot_val = list(done1[0][0].values())[0]
    assert slot_val["angle_names"] == ["甲"] and slot_val["text"]

    # serial 两棒串联：第二棒 user 必须包含第一棒清理后的产物 + 不该污染围栏
    clear_calls = []

    def serial_factory(cfg):
        class S2:
            def turn(self, system=None, user=None, **kw):
                clear_calls.append((system, user))
                if "S1_PROMPT" in system:
                    return _FakeChatResult('```text\n第一棒打磨完的提示词\n```')
                return _FakeChatResult(f"第二棒:{user} + 精致")
            def cancel(self): pass
            def cleanup(self): pass
        return S2()

    sr = runner.WorkshopRun(
        "serial",
        [{"id": "s1", "name": "初改", "prompt": "S1_PROMPT"}, {"id": "s2", "name": "润饰", "prompt": "S2_PROMPT"}],
        "原始草稿",
        {}, serial_factory,
    )
    sr_out = []
    sr.bridge.finished.connect(lambda r, e, c, ms: sr_out.append((r, e, c)))
    sr.run()
    qapp.processEvents()
    assert sr_out and not sr_out[0][1]
    last_result = list(sr_out[0][0].values())[-1]
    assert "第一棒打磨完的提示词" in clear_calls[1][1]
    assert "第一棒打磨完的提示词" in last_result["text"] and "第二棒:" in last_result["text"]

    # parallel 两角度两个结果槽各自独立
    pro = runner.WorkshopRun(
        "parallel",
        [{"id": "p1", "name": "甲视角", "prompt": "角甲"}, {"id": "p2", "name": "乙视角", "prompt": "角乙"}],
        "同一材料", {}, lambda cfg: _SimpleSess(),
    )
    pr_out = []
    pro.bridge.finished.connect(lambda r, e, c, ms: pr_out.append((r, e, c)))
    pro.run()
    qapp.processEvents()
    assert pr_out and pr_out[0][1] == ""
    assert "slot_p1" in pr_out[0][0] and "slot_p2" in pr_out[0][0]

    # cancel 真调到 session.cancel()
    cancel_seen = []

    class SlowSess:
        def __init__(self):
            self.flag = False

        def turn(self, **kw):
            for _ in range(100):
                if self.flag:
                    cancel_seen.append(True)
                    return _FakeChatResult(cancelled=True)
                time.sleep(0.02)
            return _FakeChatResult(text="too late")

        def cancel(self):
            self.flag = True

        def cleanup(self):
            pass

    controlled = ["x"]

    def slow_factory(cfg):
        s = SlowSess()
        controlled.append(s)
        return s

    cr = runner.WorkshopRun("merge", [{"id": "x", "name": "X", "prompt": "y"}], "BLOCK_ME 草稿", {}, slow_factory)
    c_done = []
    cr.bridge.finished.connect(lambda r, e, c, ms: c_done.append((r, e, c)))
    import threading

    th = threading.Thread(target=cr.run, daemon=True)
    th.start()
    time.sleep(0.2)
    cr.request_cancel()
    th.join(timeout=5.0)
    for _ in range(30):
        qapp.processEvents()
        if c_done:
            break
        time.sleep(0.03)
    assert cancel_seen, "session.cancel() 没有被实际调用！"
    assert c_done and c_done[0][2] is True  # cancelled=True 标记转给了 UI


class _SimpleSess:
    def turn(self, system=None, user=None, **kw):
        return _FakeChatResult("基于[" + (system or "")[:40] + "]的输出: " + (user or ""))

    def cancel(self):
        pass

    def cleanup(self):
        pass


# ─────────────────────────────────────────────────────────────────
# 4. Qt offscreen 真构造组件与无网络写回测试
# ─────────────────────────────────────────────────────────────────


@pytest.fixture
def isolated_utils(monkeypatch, tmp_path):
    """严格隔离所有相关模块里绑定的 PluginConfigStore 符号，每次测试新建独立空 store，绝不碰用户真配置。"""
    import app.plugins.managers.plugin_config_store as pcs

    store = MemoryStore({})
    factory = lambda: store
    monkeypatch.setattr(pcs, "PluginConfigStore", factory)
    wk = sys.modules[_PKG_NAME + ".workshop"]
    stui = sys.modules[_PKG_NAME + ".settings_ui"]
    entry = sys.modules[_PKG_NAME]
    monkeypatch.setattr(wk, "PluginConfigStore", factory)
    monkeypatch.setattr(stui, "PluginConfigStore", factory)
    monkeypatch.setattr(entry, "PluginConfigStore", factory)
    return store, tmp_path


def test_workshop_card_construction_and_writeback(qapp, pkg, isolated_utils, monkeypatch, tmp_path):
    from PyQt5.QtWidgets import QWidget, QTextEdit
    store, tmp_path2 = isolated_utils
    ym = sys.modules[_PKG_NAME + ".yimoyiyang"]
    fake_qs = ym.QuestionSource(data_dir=str(tmp_path), caps=None)
    fake_norm = ym.normalize_catalog(
        {"questions":[{"id":"q-hello","title":"测试告白题","category":"文学","prompt":"写一段情话[[photo.png]]","promptVariants":[{"label":"短提示词","prompt":"写情话"}]}]}
    )
    fake_qs._norm = fake_norm
    fake_qs.categories = lambda: ["文学"]
    def _search_sync(query="", category="", limit=100, **kw):
        return [it for it in fake_norm["questions"] if (not category or it["category"] == category)]
    fake_qs.search = _search_sync
    wk = sys.modules[_PKG_NAME + ".workshop"]
    monkeypatch.setattr(wk, "QuestionSource", lambda *a, **k: fake_qs)
    monkeypatch.setattr(wk, "AngleLibrary", lambda st, backup_dir=None: sys.modules[_PKG_NAME + ".core"].AngleLibrary(st, backup_dir=str(tmp_path)))


    _box = {"last_json": ""}
    class _B:
        class _Sig:
            def emit(self, txt): _box["last_json"] = txt
        stateChanged = _Sig()
    card = wk.WorkshopCard(None)
    card._bridge = _B()
    card._push_timer = None

    # 类 QVBoxLayout mock 避免 QWidget.__new__ 未初始化 QObject 问题：已上面调了真__init__!
    host = QWidget()
    area = QTextEdit(host)
    host.input_area = area
    area.setPlainText("我喜欢这张[[photo.png]]")
    card._ctx = {"main_widget": host}

    # 触发 ready RPC —— 验证 state JSON stringify 可解析
    res_ready = card.handle_rpc("ready", {})
    assert _box["last_json"], "ready 后必须推送状态"
    st_json = json.loads(_box["last_json"])
    assert len(st_json["angles"]) == 26

    # 编辑器内存角的搜索过滤与 double-checkbox:
    st1 = card.handle_rpc("save_selected", {"ids":["scene-composition"]})
    assert card._selected_ids == ["scene-composition"]
    card.handle_rpc("save_selected", {"ids": ["scene-composition", "spatial-physical-chain"]})
    assert len(card._selected_ids) == 2

    # 切到原题库页面并验证切换与原文占位保护
    sl_tab = card.handle_rpc("switch_tab", {"tab": "ymyy"})
    assert card._tab == "ymyy"
    sr = card.handle_rpc("ymyy_search", {"query": "告白"})
    assert sr["items"] and sr["items"][0]["url"] == "https://gallery.arenaofbias.icu/#/q-hello"
    assert card._write_text_to_input_safely("写一段全新的恋爱情话")
    assert "[[photo.png]]" in area.toPlainText()
    area.undo()
    assert area.toPlainText() == "我喜欢这张[[photo.png]]"

    # slash 输入冲让位回调：窗口可见时会自动调 hide_card 触发 closed 信号
    closed_hits = []
    card.closed.connect(lambda: closed_hits.append(1))
    wk.Widget = QWidget  # keep
    # WorkshopCard is QWidget 子类，还显示着调一次 yield：
    card.setVisible(True)
    card._run = None
    card._yield_for_composer()
    assert card.isVisible() is False and closed_hits == [1]
    card.close()


import json, tempfile


def test_settings_page_real_offscreen(qapp, pkg, isolated_utils, monkeypatch, tmp_path):
    store, _ = isolated_utils
    stui = sys.modules[_PKG_NAME + ".settings_ui"]
    # 静态单测不让插件在后台起真实浏览器进程；只要跳过它懒 _build_web_view 即可测全量 RPC 逻辑
    monkeypatch.setattr(stui.WorkshopSettingsPage, "_build_web_view", lambda self: None)
    page = stui.WorkshopSettingsPage(None)
    assert len(page._lib.all_angles()) == 26

    rd = page.handle_rpc("settings_ready", {})
    assert len(rd["angles"]) == 26 and rd["rulesText"]

    new_id = page.handle_rpc("create_setting_angle", {"name": "XYY新角度", "cat": "custom"})["id"]
    ok = page.handle_rpc("save_setting_angle", {
        "id": new_id, "name": "保存下的名字", "tagline": "一句话", "prompt": "改写规则甲、乙、丙",
        "cat": "custom", "enabled": True, "default_selected": True,
    })["saved"]
    assert ok is True
    got = stui.AngleLibrary(store, backup_dir=str(tmp_path)).get_angle(new_id)
    assert got and got["name"] == "保存下的名字"

    orig_p = page.handle_rpc("get_angle_detail", {"id": "scene-composition"})["angle"]["prompt"]
    page.handle_rpc("save_setting_angle", {
        "id": "scene-composition", "name": "被改内置", "prompt": "临时覆盖值", "cat": "model3d",
        "enabled": True, "default_selected": False, "tagline": "",
    })
    assert page.handle_rpc("get_angle_detail", {"id": "scene-composition"})["angle"]["prompt"] == "临时覆盖值"
    page.handle_rpc("reset_setting_angle", {"id": "scene-composition"})
    assert page.handle_rpc("get_angle_detail", {"id": "scene-composition"})["angle"]["prompt"] == orig_p

    dup_id = page.handle_rpc("duplicate_setting_angle", {"id": new_id})["id"]
    assert dup_id and dup_id != new_id
    page.handle_rpc("delete_setting_angle", {"id": new_id})
    assert page.handle_rpc("get_angle_detail", {"id": new_id}) == {}

    page.close()

    # 折叠卡默认「跟随当前会话」填模型下拉时无害（无 provider.list 返回也不崩）
    card = stui.CustomizeModelCard(None)
    card.show()
    card.hide()


# ─────────────────────────────────────────────────────────────────
# 5. 按钮点击不改变按钮视觉状态验收
# ─────────────────────────────────────────────────────────────────


def test_button_state_never_changes_on_click(qapp, pkg, monkeypatch):
    entry = pkg  # ui/__init__.py 本体

    class FakeIcon:
        pass

    class FakeButton:
        def __init__(self):
            self._icon = FakeIcon()
            self._enabled = True

        def icon(self):
            return self._icon

        def setIcon(self, i):
            self._icon = i

        def isEnabled(self):
            return self._enabled

    fake_btn = FakeButton()
    orig_icon = fake_btn.icon()

    class FakeCM:
        def __init__(self):
            self.vis = False

        def show_card(self, cid, wid):
            self.vis = True

        def hide_card(self, cid, wid):
            self.vis = False

    class FakeReg:
        def __init__(self):
            self.shown = False

        def reveal_floating_card(self, cid, main_widget=None):
            self.shown = True

        def hide_floating_card_globally(self, cid, main_widget=None):
            self.shown = False

    class FakeMain:
        _card_manager = FakeCM()
        _window_id = "win-test"
        _plugin_input_buttons = [fake_btn]
        input_area = None

    mw = FakeMain()
    reg = FakeReg()
    monkeypatch.setattr(entry.UIPluginRegistry, "get_instance", staticmethod(lambda: reg))

    # 连点三次（开/关/开）
    entry._on_button_clicked({"main_widget": mw, "window_id": "win-test"})
    entry._on_button_clicked({"main_widget": mw, "window_id": "win-test"})
    entry._on_button_clicked({"main_widget": mw, "window_id": "win-test"})

    assert fake_btn.icon() is orig_icon, "按钮图标对象被改写"
    assert fake_btn.icon() is not None
    assert fake_btn.isEnabled() is True


def test_runner_recovers_partial_text_on_length_truncation(pkg):
    """模拟上游返回 finish_reason=length 且 result.text 为空但 messages 里存有已生成正文的场景：必须捞起恢复而不是报 0 字。"""
    from PyQt5.QtCore import QEventLoop

    runner = sys.modules[_PKG_NAME + ".runner"]

    class TruncatedResult:
        text = ""  # 模拟 EngineSession 遇到 err 时 text 置空
        error = "[输出截断] 模型回复被 max_tokens 上限截断（finish_reason=length），请提高最大输出"
        cancelled = False
        timed_out = False
        messages = [
            {"role": "system", "content": "system prompt"},
            {"role": "user", "content": "原稿"},
            {"role": "assistant", "content": "【任务】\n请帮我写一个已经写出来的半截提示词正文，细节很丰富。"},
        ]

    def factory(cfg):
        class SessTrunc:
            def turn(self, **kw):
                return TruncatedResult()
            def cancel(self): pass
            def cleanup(self): pass
        return SessTrunc()

    job = runner.WorkshopRun("merge", [{"id": "x", "name": "测试截断", "prompt": "p"}], "draft 原文", {}, factory)
    got_res = []
    job.bridge.partial.connect(lambda k, n, t, ms: got_res.append((k, t)))
    fin = []
    job.bridge.finished.connect(lambda r, e, c, ms: fin.append((r, e, c)))
    job.run()
    # partial 直接连在同一个线程测 run() 内，没有跨线程信号队列延迟直接已收：
    assert got_res, "截断时生成的部分正文被丢弃了，没有 emit partial 信号！"
    assert "已经写出来的半截提示词正文" in got_res[0][1]
    assert fin and fin[0][1] == ""  # 截断分出在已拿到可用正文时应视为可用结果而非致命失败卡死用户
