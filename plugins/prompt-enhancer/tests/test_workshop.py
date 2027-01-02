# -*- coding: utf-8 -*-
"""提示词优化工坊核心逻辑与 Qt offscreen 单测。

跑法（在插件仓库根目录）：
    QT_QPA_PLATFORM=offscreen python -m pytest plugins/prompt-enhancer/tests -q
（需要 PYTHONPATH 指向宿主根目录以导入公开 SDK）

安全纪律：配置读写使用内存替身，文件缓存使用隔离目录，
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
HOST_ROOT = os.environ.get("DRIFOX_HOST_ROOT")

# 让 plugin 目录能以 pe_test 包名导入（不触发 __init__.py 里 registry 注册界面）
_PKG_NAME = "_pe_test_pkg"

if HOST_ROOT and HOST_ROOT not in sys.path and Path(HOST_ROOT).is_dir():
    sys.path.insert(0, HOST_ROOT)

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
    pytest.importorskip("plugins.qt_frontend")  # 加载桌面 SDK 的公开导出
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
    """模拟配置存储：对 schema fields str() 强转，未声明键原封不动，写空串视为删除。"""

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
    cat_obj = lib.create_category("公文格式参考")
    lib.create_angle("公文精修术", "不要带可爱语气", category=cat_obj["id"])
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
    """从 SDK 入口模拟当前插件自己的配置能力。"""
    import drifox_zero.sdk as sdk

    monkeypatch.setenv("DRIFOX_DATA_DIR", str(tmp_path))
    store = MemoryStore({})
    store.caps = {
        "plugin.config.read": lambda key, default=None: store.get("prompt-enhancer", key, default),
        "plugin.config.write": lambda values: store.set_values("prompt-enhancer", values),
        "storage.data_dir": tmp_path,
    }
    monkeypatch.setattr(sdk, "caps_for", lambda name, **kw: store.caps.get(name))
    return store, tmp_path


def _input_caps(window):
    from drifox_zero.sdk import pool_for

    pool = pool_for(plugin="prompt-enhancer", surface="ui", host=window)
    return {name: pool[name] for name in ("input.read", "input.write", "input.subscribe", "ui.clipboard.write")}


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
    card.set_context({"capabilities": _input_caps(host)})

    # 触发 ready RPC —— 验证 state JSON stringify 可解析
    card.handle_rpc("ready", {})
    assert _box["last_json"], "ready 后必须推送状态"
    st_json = json.loads(_box["last_json"])
    assert len(st_json["angles"]) == 26

    # 编辑器内存角的搜索过滤与 double-checkbox:
    card.handle_rpc("save_selected", {"ids": ["scene-composition"]})
    assert card._selected_ids == ["scene-composition"]
    card.handle_rpc("save_selected", {"ids": ["scene-composition", "spatial-physical-chain"]})
    assert len(card._selected_ids) == 2

    # 切到原题库页面并验证切换与原文占位保护
    card.handle_rpc("switch_tab", {"tab": "ymyy"})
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

    # 无 provider.list 时，统一设置页仍能跟随当前会话。
    page.show()
    assert page.model_selector._pcombo.currentData() == ""
    page.hide()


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

    toggles = []

    def toggle(cid):
        toggles.append(cid)
        return True

    for _ in range(3):
        entry._on_button_clicked({"capabilities": {"ui.card.show": toggle}})
    assert toggles == [entry.WORKSHOP_CARD_ID] * 3

    assert fake_btn.icon() is orig_icon, "按钮图标对象被改写"
    assert fake_btn.icon() is not None
    assert fake_btn.isEnabled() is True


def test_runner_recovers_partial_text_on_length_truncation(pkg):
    """模拟上游返回 finish_reason=length 且 result.text 为空但 messages 里存有已生成正文的场景：必须捞起恢复而不是报 0 字。"""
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


def test_empty_selection_and_backup_rotation(pkg, tmp_path):
    store = MemoryStore()
    lib = pkg.core.AngleLibrary(store, str(tmp_path))
    assert lib.last_selected_ids() == []
    assert lib.resolve_angles([], "general")[0]["name"] == "通用优化"
    assert "微缩" not in lib.resolve_angles([], "general")[0]["prompt"]
    lib.update_angle("scene-composition", {"default_selected": True})
    assert lib.last_selected_ids() == ["scene-composition"]
    lib.save_last_selected([], "concise")
    restored = pkg.core.AngleLibrary(store)
    assert restored.last_selected_ids() == []
    assert restored.prefs()["quick_style"] == "concise"
    lib.update_prefs(output_tokens=32768)
    revisions = [
        json.loads((tmp_path / ("workshop_state_backup.json" + suffix)).read_text())["revision"]
        for suffix in ("", ".1", ".2")
    ]
    latest = store.raw["workshop_state"]["revision"]
    assert revisions == [latest, latest - 1, latest - 2]


@pytest.fixture
def editor(pkg, isolated_utils, monkeypatch):
    from PyQt5.QtWidgets import QWidget, QTextEdit

    window = QWidget()
    window.input_area = QTextEdit(window)
    window.input_area.setPlainText("输入框原稿")
    window._attachments = []
    jobs = []
    monkeypatch.setattr(pkg, "_start_job", lambda run, ctx: jobs.append(run))
    card = pkg.workshop.WorkshopCard()
    card.set_context({"capabilities": {
        **_input_caps(window),
        "model.config": lambda: {"模型名称": "会话模型"},
        "model.config_for": lambda q: {"模型名称": q},
        "ui.notify": lambda *a, **kw: None,
    }})
    card.show_card()
    yield card, window, jobs
    card.close()
    window.close()


def test_preview_retry_and_write_conflict(editor, isolated_utils):
    card, window, jobs = editor
    store, _ = isolated_utils
    store.set_values("prompt-enhancer", {"enhance_provider": "provider", "enhance_model": "chosen"})
    card.library().update_prefs(output_tokens=32768)
    area = window.input_area
    body = "长" * 120000 + "末尾也必须保留"
    card.handle_rpc("run_selected", {"draft": body, "extra": "更短"})
    state = card._build_state()
    assert state["running"] and state["modelLabel"] == "provider:chosen"
    assert jobs[0].model_cfg["最大输出"] == 32768
    assert jobs[0].draft_text == body
    assert jobs[0].angles[0]["name"] == "通用优化"
    assert area.toPlainText() == "输入框原稿"
    args = {"action": "replace", "text": "优化结果"}
    with pytest.raises(ValueError):
        card.handle_rpc("apply_result", args)
    card.handle_rpc("on_esc", {})
    assert jobs[0].controller.cancelled and card._build_state()["cancelling"]
    card._on_done({}, "", True, 50)
    area.setPlainText("改过的原文")
    card.handle_rpc("retry", {})
    assert jobs[1].draft_text == body and jobs[1].extra_requirement == "更短"
    card._on_done({"slot": {"text": "优化结果"}}, "", False, 120)
    assert not card._build_state()["running"]
    card.handle_rpc("switch_tab", {"tab": "angles"})
    card.handle_rpc("view_result", {})
    assert card.handle_rpc("apply_result", args)["conflictPrompt"]
    area.setPlainText("二次修改")
    args["confirmedConflict"] = True
    assert card.handle_rpc("apply_result", args)["conflictPrompt"]
    assert area.toPlainText() == "二次修改"
    assert card.handle_rpc("apply_result", args)["applied"]
    assert area.toPlainText() == "优化结果"
    assert card._build_state()["viewMode"] == "choose"
    area.undo()
    assert area.toPlainText() == "二次修改"


def test_catalog_paging_and_separate_draft(pkg, editor):
    card, window, jobs = editor
    questions = [
        {"id": f"q-{i}", "category": "文学", "prompt": "甲" * 801 + f"稿件{i}"}
        for i in range(135)
    ]
    card._qstore._norm = pkg.yimoyiyang.normalize_catalog({"questions": questions})
    card.handle_rpc("switch_tab", {"tab": "ymyy"})
    data = card.handle_rpc("ymyy_search", {"offset": 120})
    assert data["total"] == 135 and data["items"][-1]["id"] == "q-134"
    assert card.handle_rpc("ymyy_search", {"query": "稿件134"})["total"] == 1
    card.handle_rpc("take_ymyy_draft", {"text": "借题精修", "category": "文学", "runAfter": True})
    assert jobs[0].draft_text == "借题精修"
    assert jobs[0].angles[0]["category"] == "writing"
    assert window.input_area.toPlainText() == "输入框原稿"
    assert card.library().last_selected_ids() == []


def test_selection_limit_hidden_and_empty_draft(editor):
    card, window, jobs = editor
    ids = ["scene-composition", "art-direction"]
    card.handle_rpc("set_max_sel", {"max": 1})
    card.handle_rpc("save_selected", {"ids": ids[:1]})
    with pytest.raises(ValueError):
        card.handle_rpc("save_selected", {"ids": ids})
    assert card._build_state()["selectedIds"] == ids[:1]
    card.library().update_angle(ids[0], {"enabled": False})
    with pytest.raises(ValueError):
        card.handle_rpc("run_selected", {"ids": ids[:1]})
    with pytest.raises(ValueError):
        card.handle_rpc("run_selected", {"draft": " "})
    assert card._tab == "angles" and not jobs


def test_partial_results_keep_notice_in_all_modes(pkg, editor):
    card, _, _ = editor
    angles = card.library().enabled_angles()[:2]
    calls = []

    class Session(_SimpleSess):
        def turn(self, **kw):
            calls.append(kw)
            return _FakeChatResult("只生成一部分", error="finish_reason=length")

    for mode in ("serial", "merge", "parallel"):
        calls.clear()
        job = pkg.runner.WorkshopRun(mode, angles, "原文", {}, lambda cfg: Session())
        job.run()
        assert len(calls) == (2 if mode == "parallel" else 1)
        for k, item in job.results.items():
            card._on_partial(k, item["angle_names"], item["text"], 5)
        card._on_done(job.results, "", False, 10)
        state = card._build_state()
        assert state["bannerKind"] == "warn"
        assert all("上限" in item["notice"] for item in state["results"].values())


def test_settings_single_provider_and_saved_model(pkg, isolated_utils, monkeypatch):
    store, _ = isolated_utils
    store.set_values("prompt-enhancer", {"enhance_provider": "one", "enhance_model": "model:tag"})
    caps = {
        "provider.list": lambda: [{"id": "one", "display_name": "唯一服务商"}],
        "model.enumerate": lambda pid: [{"name": "first"}, {"name": "model:tag"}],
    }
    store.caps.update(caps)
    widget = pkg.settings_ui.ModelSelector()
    widget.show()
    assert widget._pcombo.currentData() == "one"
    assert widget._mcombo.currentData() == "model:tag"
    widget._pcombo.setCurrentIndex(0)
    assert not widget._mcombo.isEnabled()
    assert pkg._model_choice(store) == ("", "")
    widget._pcombo.setCurrentIndex(1)
    widget._mcombo.setCurrentIndex(1)
    assert pkg._model_choice(store) == ("one", "first")
    widget.hide()
    store.caps["provider.list"] = lambda: [{"id": "one"}, {"id": "two"}]
    store.caps["model.enumerate"] = lambda pid: [{"name": "new"}]
    widget.show()
    assert widget._pcombo.findData("two") >= 0
    assert widget._mcombo.findData("new") >= 0
    assert widget._mcombo.currentData() == "first"
    assert pkg._model_choice(store) == ("one", "first")
    widget.close()


def test_settings_invalid_value_does_not_replace_prompt(pkg, isolated_utils, monkeypatch):
    cls = pkg.settings_ui.WorkshopSettingsPage
    monkeypatch.setattr(cls, "_build_web_view", lambda self: None)
    page = cls()
    key = "scene-composition"
    old = page._lib.get_angle(key)["prompt"]
    with pytest.raises(ValueError):
        page.handle_rpc("save_setting_angle", {"id": key, "prompt": " "})
    assert page._lib.get_angle(key)["prompt"] == old
    page.handle_rpc("save_setting_prefs", {"maxSel": 4, "outputTokens": 32768, "rulesEnabled": False})
    state = page.handle_rpc("settings_ready", {})
    assert (state["maxSel"], state["outputTokens"], state["rulesText"]) == (4, 32768, "")
    page.close()


@pytest.mark.parametrize("enabled", [True, False])
def test_settings_injected_into_model_request(pkg, editor, monkeypatch, enabled):
    """从设置页保存指令及偏好，核对实际传入会话的系统消息和模型参数。"""
    card, _, jobs = editor
    monkeypatch.setattr(pkg.settings_ui.WorkshopSettingsPage, "_build_web_view", lambda self: None)
    page = pkg.settings_ui.WorkshopSettingsPage()
    first, second = [a["id"] for a in page._lib.enabled_angles()[:2]]
    page.handle_rpc("save_setting_angle", {"id": first, "patch": {"prompt": "保留测试编号"}})
    page.handle_rpc("save_setting_prefs", {"maxSel": 5, "mode": "merge", "outputTokens": 32768})
    page.handle_rpc("save_setting_prefs", {"rulesEnabled": enabled})
    assert page._lib.prefs()["max_selection"] == 5
    rules = page._lib.prefs()["global_rules_default"]
    calls = []

    def create(name, model_config_override, hook_policy_id):
        assert name == "prompt-enhancer" and hook_policy_id == "none"
        assert model_config_override["最大输出"] == 32768

        def turn(**kwargs):
            calls.append(kwargs)
            return _FakeChatResult("已优化")

        return types.SimpleNamespace(turn=turn, cleanup=lambda: None)

    card._ctx["capabilities"]["engine.session"] = create
    card.handle_rpc("run_selected", {"ids": [first, second], "draft": "测试草稿", "extra": "限制为三段"})
    jobs[0].run()
    assert len(calls) == 1
    request = calls[0]
    assert request["user"] == "测试草稿" and request["tools"] == []
    assert "保留测试编号" in request["system"] and "限制为三段" in request["system"]
    assert (rules in request["system"]) is enabled
    assert ("通用底线" in request["system"]) is enabled
    page.close()


def test_write_preserves_current_attachments_only(editor):
    card, window, _ = editor
    window._attachments = ["/a/old.txt"]
    card.show_card()
    window._attachments = [r"C:\new\图.png"]
    assert card._write_text_to_input_safely("新稿", append_txt=True)
    # 仅在附件栏的媒体没有正文占位，写回与撤销都应保留这个附件。
    assert window.input_area.toPlainText() == "输入框原稿\n\n新稿"
    assert window._attachments == [r"C:\new\图.png"]
    window.input_area.undo()
    assert window.input_area.toPlainText() == "输入框原稿"
    assert window._attachments == [r"C:\new\图.png"]


def test_direct_path_honors_model_style_and_output_limit(pkg, editor, isolated_utils, monkeypatch):
    from PyQt5.QtWidgets import QApplication
    card, window, jobs = editor
    store, _ = isolated_utils
    store.set_values("prompt-enhancer", {"enhance_provider": "one", "enhance_model": "chosen"})
    card.library().save_last_selected([], "structure")
    card.library().update_prefs(output_tokens=32768)
    monkeypatch.setattr(pkg, "_notify", lambda *args: None)
    copied = []
    monkeypatch.setattr(QApplication, "clipboard", lambda: types.SimpleNamespace(setText=copied.append))
    pkg._run_direct_enhance(card._ctx)
    job = jobs[0]
    assert job.model_cfg["模型名称"] == "one:chosen"
    assert job.model_cfg["最大输出"] == 32768
    assert job.angles[0]["id"] == "quick-structure"
    job.bridge.finished.emit({"x": {"text": "半份结果", "notice": "截断"}}, "", False, 50)
    QApplication.processEvents()
    assert copied == ["半份结果"]
    assert window.input_area.toPlainText() == "输入框原稿"
    assert not pkg._direct_jobs


def _servo_checks(view):
    from PyQt5.QtTest import QTest

    def evaluate(script):
        out = []
        view.page().runJavaScript(script, out.append)
        for _ in range(150):
            if out:
                return out[0]
            QTest.qWait(10)
        pytest.fail("Servo 求值超时")

    def wait_for(script):
        for _ in range(100):
            if evaluate(script):
                return
            QTest.qWait(25)
        pytest.fail(f"等待网页状态超时 {script}")

    return evaluate, wait_for


@pytest.mark.skipif(os.environ.get("DRIFOX_TEST_SERVO") != "1", reason="需本机安装 Servo 运行时")
def test_servo_workshop_interactions(editor, qapp):
    """真实异步桥和 Servo 布局，模型以手动完成信号替代。"""
    from PyQt5.QtTest import QTest

    card, window, jobs = editor
    card.resize(880, 486)
    card.show()
    evaluate, wait_for = _servo_checks(card._web_view)
    wait_for("typeof host !== 'undefined' && !!host && $('draft').value === '输入框原稿'")
    evaluate("$('draft').value='第一行\\n第二行'; $('draft').oninput(); $('restore').click()")
    wait_for("!$('undoRestore').hidden && $('draft').value === '输入框原稿'")
    evaluate("$('undoRestore').click()")
    wait_for("$('draft').value === '第一行\\n第二行' && $('undoRestore').hidden")
    evaluate("$('restore').click(); $('draft').oninput()")
    wait_for("$('undoRestore').hidden")
    card.resize(320, 200)
    wait_for("window.innerWidth === 320 && $('extra').getBoundingClientRect().bottom <= 163")
    card.resize(880, 486)
    wait_for("window.innerWidth === 880")
    evaluate("$('more').click()")
    wait_for("$('angles').scrollHeight > $('angles').clientHeight && document.querySelectorAll('.pick').length === 26")
    evaluate("document.querySelector('.pick').click(); document.querySelectorAll('.pick')[1].click()")
    wait_for("!$('mode').hidden && $('meta').textContent.includes('2 / 3')")
    evaluate("$('mode').value = 'parallel'; $('mode').onchange()")
    wait_for("S.execMode === 'parallel'")
    evaluate("$('start').click()")
    wait_for("!$('stop').hidden && $('replace').hidden")
    assert jobs[0].mode == "parallel"
    results = {"slot_" + a["id"]: {"text": a["name"], "angle_names": [a["name"]]} for a in jobs[0].angles}
    card._on_done(results, "", False, 100)
    wait_for("!$('versions').hidden && !$('replace').hidden")
    evaluate("$('reply').value='第一版编辑'; $('reply').oninput(); $('versions').lastChild.click()")
    evaluate("$('reply').value='第二版编辑'; $('reply').oninput(); $('versions').firstChild.click()")
    assert evaluate("$('reply').value") == "第一版编辑"
    window.input_area.setPlainText("新原稿")
    evaluate("$('replace').click()")
    wait_for("!$('confirm').hidden")
    assert window.input_area.toPlainText() == "新原稿"
    evaluate("$('accept').click()")
    for _ in range(60):
        if not card.isVisible():
            break
        QTest.qWait(25)
    assert window.input_area.toPlainText() == "第一版编辑"
    window.input_area.undo()
    assert window.input_area.toPlainText() == "新原稿"


def test_conversion_failure_keeps_complete_text_and_single_undo(pkg, qapp):
    from PyQt5.QtWidgets import QTextEdit

    area = QTextEdit()
    area.setPlainText("原文[[图.png]]")

    def failed_conversion(paths):
        raise RuntimeError("模拟宿主恢复胶囊失败")

    area.convert_placeholders_to_mentions = failed_conversion
    host = types.SimpleNamespace(input_area=area, _attachments=["/a/图.png"])
    _input_caps(host)["input.write"]("结果🌟", preserve_mentions=True)
    assert area.toPlainText() == "结果🌟\n[[图.png]]"
    area.undo()
    assert area.toPlainText() == "原文[[图.png]]"
    area.close()


def test_settings_return_to_workshop(pkg, editor, isolated_utils, monkeypatch):
    """两个返回按钮都通知宿主关闭设置，找不到对话时保留设置页和旧选择。"""
    card, _, _ = editor
    calls = []
    caps = isolated_utils[0].caps
    import drifox_zero.sdk as sdk

    def current_pool(*, plugin, surface, active):
        assert (plugin, surface, active) == ("prompt-enhancer", "ui", True)
        return caps

    monkeypatch.setattr(sdk, "pool_for", current_pool)
    caps["ui.settings.close"] = lambda: calls.append("closed") or True
    caps["ui.card.show"] = lambda key, **kw: calls.append(key) or False
    monkeypatch.setattr(pkg.settings_ui.WorkshopSettingsPage, "_build_web_view", lambda self: None)
    page = pkg.settings_ui.WorkshopSettingsPage()
    args = {"id": "scene-composition"}
    with pytest.raises(RuntimeError, match="对话窗口"):
        page.handle_rpc("open_workshop_with_angle", args)
    assert calls == [pkg.WORKSHOP_CARD_ID] and not card.library().last_selected_ids()
    def reveal(key, *, payload, reveal):
        assert reveal
        calls.append(key)
        return card.on_card_revealed(payload)

    caps["ui.card.show"] = reveal
    page.handle_rpc("open_workshop_with_angle", args)
    assert card._selected_ids == [args["id"]]
    assert calls[-2:] == [pkg.WORKSHOP_CARD_ID, "closed"]
    page.handle_rpc("open_workshop", {})
    assert calls[-4:] == [pkg.WORKSHOP_CARD_ID, "closed"] * 2
    page.close()


def test_runtime_only_uses_sdk_and_declared_capabilities():
    """阻止宿主内部导入、私有控件定位和未声明能力回流。"""
    import ast

    manifest = json.loads((PLUGIN_ROOT / ".drifox-plugin/plugin.json").read_text(encoding="utf-8"))
    used = set()
    for path in (PLUGIN_ROOT / "ui").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] in {"app", "drifox_zero"}:
                assert node.module == "drifox_zero.sdk", path
            if isinstance(node, ast.Import):
                assert all(alias.name.split(".")[0] != "app" for alias in node.names), path
            if isinstance(node, ast.Attribute):
                assert node.attr not in {"clipboard", "openUrl", "findChild", "findChildren", "parentWidget"}, path
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert node.value not in {"main_widget", "_card_manager", "_settings_popup", "servoSelectDialog", "services"}
            if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
                func = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                if func in {"caps_for", "capability", "_caps"}:
                    used.add(node.args[0].value)
    assert used <= set(manifest["capabilities"])
    assert {"ui.settings.open", "ui.settings.close", "plugin.config.write", "input.subscribe"} <= used


def test_quick_menu_positions_above_anchor_and_flips_at_top(pkg, qapp):
    from PyQt5.QtCore import QRect
    from PyQt5.QtGui import QGuiApplication

    from _pe_test_pkg.quick_menu import make_quick_menu

    bounds = QGuiApplication.primaryScreen().availableGeometry()
    anchor = (bounds.center().x(), bounds.bottom() - 50, 26, 26)
    menu, pos = make_quick_menu({"anchor_rect": anchor})
    assert pos.x() + menu.width() == anchor[0] + anchor[2]
    assert pos.y() + menu.height() == anchor[1] - 6
    top_left = QRect(bounds.left(), bounds.top(), 26, 26)
    flipped = menu.popup_position(top_left, bounds.center())
    assert flipped.x() == bounds.left()
    assert flipped.y() == top_left.bottom() + 1 + 6
    assert bounds.contains(QRect(flipped, menu.size()))


def test_quick_menu_renders_and_uses_native_keyboard(pkg, qapp):
    from PyQt5.QtCore import QPoint, QTimer, Qt
    from PyQt5.QtGui import QFontMetrics, QGuiApplication
    from PyQt5.QtTest import QTest

    from _pe_test_pkg.quick_menu import QuickMenu

    menu = QuickMenu()
    pos = QGuiApplication.primaryScreen().availableGeometry().center()
    frames = []

    def select_append():
        QTest.keyClick(menu, Qt.Key_Down)
        frames.append((menu.activeAction(), menu.grab()))
        QTest.keyClick(menu, Qt.Key_Down)
        QTest.keyClick(menu, Qt.Key_Return)

    QTimer.singleShot(0, select_append)
    assert menu.exec_(pos) is menu.append
    active, frame = frames[0]
    assert active is menu.replace
    assert not frame.isNull()
    image = frame.toImage()
    row = menu.actionGeometry(menu.replace)
    content_width = row.width() - 18
    label, hint = menu.replace.text().split("\t")
    assert content_width > QFontMetrics(menu.font()).horizontalAdvance(label) + QFontMetrics(menu._hint_font).horizontalAdvance(hint)
    assert row.height() >= QFontMetrics(menu.font()).height()
    assert image.pixelColor(0, 0).alpha() == 0
    dpr = frame.devicePixelRatio()

    def color_at(point):
        return image.pixelColor(round(point.x() * dpr), round(point.y() * dpr))

    assert color_at(QPoint(row.left() + 4, row.center().y())) != color_at(QPoint(row.left() + 4, menu.actionGeometry(menu.append).center().y()))
    QTimer.singleShot(0, lambda: QTest.keyClick(menu, Qt.Key_Escape))
    assert menu.exec_(pos) is None


def test_right_click_and_popup_use_same_link(editor, pkg, monkeypatch):
    from PyQt5.QtWidgets import QMenu

    card, _, _ = editor
    calls = []
    card._ctx["capabilities"]["ui.settings.open"] = lambda *, tab: calls.append(tab) or True
    monkeypatch.setattr(QMenu, "exec_", lambda menu, pos: menu.actions()[-1])
    pkg._on_button_right_clicked(card._ctx)
    card.handle_rpc("open_settings", {})
    assert calls == ["workshop", "workshop"]


def test_denied_link_keeps_workshop_and_does_not_fall_back(editor, isolated_utils):
    card, _, _ = editor
    isolated_utils[0].caps["ui.settings.open"] = lambda **kwargs: pytest.fail("不应越过注入池")
    closed = []
    card.closed.connect(lambda: closed.append(True))
    with pytest.raises(RuntimeError, match="设置页"):
        card.handle_rpc("open_settings", {})
    assert not closed


def test_async_direct_append_never_writes_to_another_session(pkg, editor, qapp, monkeypatch):
    from PyQt5.QtWidgets import QApplication

    card, window, jobs = editor
    copied = []
    monkeypatch.setattr(pkg, "_notify", lambda *a, **kw: None)
    monkeypatch.setattr(QApplication, "clipboard", lambda: types.SimpleNamespace(setText=copied.append))
    window._current_session_id = "original"
    pkg._run_direct_enhance(card._ctx, append_mode=True)
    pkg._run_direct_enhance(card._ctx, append_mode=True)
    assert len(jobs) == 1
    window._current_session_id = "next"
    window.input_area.setPlainText("另一会话")
    jobs[0].bridge.finished.emit({"x": {"text": "旧结果"}}, "", False, 50)
    qapp.processEvents()
    assert window.input_area.toPlainText() == "另一会话"
    assert copied == ["旧结果"]
    assert not pkg._direct_jobs


def test_copy_and_external_links_require_capabilities(editor):
    card, _, _ = editor
    caps = card._ctx["capabilities"]
    messages = []
    caps.pop("ui.clipboard.write")
    with pytest.raises(RuntimeError, match="剪贴板权限"):
        card._rpc_apply_result("copy", "正文", {})
    with pytest.raises(RuntimeError, match="插件权限"):
        card.handle_rpc("open_external_url", {"url": "https://example.org/"})
    caps["ui.clipboard.write"] = lambda value: messages.append(value) or True
    caps["ui.url.open"] = lambda url: messages.append(url) or True
    assert card._rpc_apply_result("copy", "正文", {}) == {"copied": True}
    card.handle_rpc("open_external_url", {"url": "https://example.org/"})
    assert messages == ["正文", "https://example.org/"]


def test_background_pool_runs_model_and_catalog(pkg, isolated_utils, qapp):
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QTextEdit
    from drifox_zero.sdk import pool_for

    area = QTextEdit()
    host = types.SimpleNamespace(input_area=area, _attachments=[])
    pool = pool_for(plugin="prompt-enhancer", surface="ui", host=host)
    caps = {
        **_input_caps(host),
        "task.background": pool["task.background"],
        "model.config": lambda: {"模型名称": "测试模型"},
        "engine.session": lambda *args, **kwargs: _SimpleSess(),
        "net.http": lambda *args, **kwargs: {"ok": True, "text": json.dumps({
            "questions": [{"id": "q-1", "prompt": "示例题面"}]
        })},
    }
    card = pkg.workshop.WorkshopCard()
    card.set_context({"capabilities": caps})
    try:
        card.handle_rpc("run_selected", {"draft": "新原稿"})
        card._qstore.ensure_loaded(force_refresh=True)
        for _ in range(100):
            QTest.qWait(20)
            if card._run is None and not card._qstore.loading:
                break
        assert card._run is None
        assert "新原稿" in card._results[card._active_slot]["text"]
        assert card._qstore.count() == 1
        assert not area.toPlainText()
        caps.pop("task.background")
        card.handle_rpc("run_selected", {"draft": "无权限"})
        card._qstore.ensure_loaded(force_refresh=True)
        qapp.processEvents()
        assert card._run is None and "后台任务权限" in card._banner_text
        assert not card._qstore.loading
    finally:
        card.close()
        area.close()
