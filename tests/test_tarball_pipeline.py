# -*- coding: utf-8 -*-
"""tarball 分发链路的回归测试

覆盖 2026-11 事故链上的三个确定行为：
1. 构建可复现 —— 同一份源码两次构建 sha256 必须一致
   （清单记录 sha，客户端据此校验；gzip 头带构建时间会让 sha 每次都不同）
2. 冒烟门禁能拦坏包 —— bili-scroll 事故形态（包内 deps 缺子模块）
3. 冒烟门禁 fail-closed —— 门禁模块不可用时必须拒绝发布，不能静默放行

工具模块在 tools/ 下，非包结构，走 importlib 按路径加载。
"""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import io
import sys
import tarfile
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"

def _load_tool(name: str):
    """从 tools/ 按文件路径加载模块"""
    mod_name = f"_tool_{name}"
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    path = TOOLS_DIR / f"{name}.py"
    if not path.exists():
        pytest.skip(f"工具不存在: {path}")
    # smoke_check_tarball 内部按裸名 import 兄弟模块时依赖 tools/ 在 sys.path
    if str(TOOLS_DIR) not in sys.path:
        sys.path.insert(0, str(TOOLS_DIR))
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module

def _make_plugin(tmp_path: Path, name: str = "demo") -> Path:
    """构造一个最小可构建的插件目录"""
    plugin = tmp_path / "plugins" / name
    (plugin / ".drifox-plugin").mkdir(parents=True)
    (plugin / ".drifox-plugin" / "plugin.json").write_text(
        '{"name": "%s", "version": "1.0.0"}' % name, encoding="utf-8"
    )
    (plugin / "__init__.py").write_text("", encoding="utf-8")
    (plugin / "main.py").write_text("VALUE = 1\n", encoding="utf-8")
    return plugin

class TestBuildReproducible:
    """构建产物必须可复现，否则清单记录的 sha256 无法校验已发布的 asset"""

    def test_same_source_same_sha(self, tmp_path):
        builder = _load_tool("build_plugin_tarballs")
        plugin = _make_plugin(tmp_path)

        out1 = tmp_path / "a.tar.gz"
        out2 = tmp_path / "b.tar.gz"
        sha1, size1 = builder.build_tarball(plugin, None, out1, None)
        # 间隔超过 1 秒，确保「把当前时间写进 gzip 头」的实现会暴露
        time.sleep(1.2)
        sha2, size2 = builder.build_tarball(plugin, None, out2, None)

        assert sha1 == sha2, "同一份源码两次构建 sha256 不同：gzip 头可能在写构建时间"
        assert size1 == size2

    def test_gzip_header_mtime_is_zero(self, tmp_path):
        """直接查 gzip 头：mtime 必须归零，而不是依赖文件系统时间恰好相同"""
        builder = _load_tool("build_plugin_tarballs")
        plugin = _make_plugin(tmp_path)
        out = tmp_path / "c.tar.gz"
        builder.build_tarball(plugin, None, out, None)

        with open(out, "rb") as fh:
            header = fh.read(10)
        # gzip 头：magic(2) method(1) flags(1) mtime(4) ...
        assert header[:2] == b"\x1f\x8b"
        mtime_bytes = header[4:8]
        assert mtime_bytes == b"\x00\x00\x00\x00", (
            f"gzip 头 mtime 未归零（{mtime_bytes.hex()}），构建产物不可复现"
        )

    def test_member_metadata_normalized(self, tmp_path):
        """tar 成员的 uid/gid/uname/mtime 也必须归零，避免构建机差异进产物"""
        builder = _load_tool("build_plugin_tarballs")
        plugin = _make_plugin(tmp_path)
        out = tmp_path / "d.tar.gz"
        builder.build_tarball(plugin, None, out, None)

        with tarfile.open(out, "r:gz") as tf:
            members = tf.getmembers()
        assert members, "包内无成员"
        for m in members:
            assert m.uid == 0 and m.gid == 0
            assert m.uname == "" and m.gname == ""
            assert m.mtime == 0

class TestSmokeCheckRejectsBrokenPackage:
    """冒烟门禁必须拦住 bili-scroll 事故形态的坏包"""

    def _build_broken_tarball(self, tmp_path: Path) -> Path:
        """构造坏包：业务代码 from bilibili_api import login_v2，
        但 deps/bilibili_api/__init__.py 里没有 login_v2（事故原形态）"""
        tar_path = tmp_path / "broken-1.0.0-all.tar.gz"
        files = {
            ".drifox-plugin/plugin.json": '{"name": "broken", "version": "1.0.0"}',
            "main.py": "from bilibili_api import login_v2\n\nprint(login_v2)\n",
            "deps/bilibili_api/__init__.py": "# 空壳，没有 login_v2\n",
        }
        with tarfile.open(tar_path, "w:gz") as tf:
            for name, content in files.items():
                data = content.encode("utf-8")
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mtime = 0
                tf.addfile(info, io.BytesIO(data))
        return tar_path

    def test_rejects_missing_submodule(self, tmp_path):
        smoke = _load_tool("smoke_check_tarball")
        tarball = self._build_broken_tarball(tmp_path)
        ok, errors, _warnings = smoke.smoke_check(tarball)
        assert not ok, "缺子模块的坏包必须被门禁拒绝"
        assert errors, "拒绝时必须给出可读原因"

    def test_accepts_good_package(self, tmp_path):
        """正向对照：同一形态但子模块存在时必须通过，避免门禁变成「一律拒绝」"""
        smoke = _load_tool("smoke_check_tarball")
        tar_path = tmp_path / "good-1.0.0-all.tar.gz"
        files = {
            ".drifox-plugin/plugin.json": '{"name": "good", "version": "1.0.0"}',
            "main.py": "from bilibili_api import login_v2\n\nprint(login_v2)\n",
            "deps/bilibili_api/__init__.py": "",
            "deps/bilibili_api/login_v2.py": "def login():\n    return 1\n",
        }
        with tarfile.open(tar_path, "w:gz") as tf:
            for name, content in files.items():
                data = content.encode("utf-8")
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mtime = 0
                tf.addfile(info, io.BytesIO(data))

        ok, errors, _warnings = smoke.smoke_check(tar_path)
        assert ok, f"好包被误杀: {errors}"

    def test_rejects_manifest_version_mismatch(self, tmp_path):
        """包内 manifest 版本与文件名不符必须拒绝（防止发错包）"""
        smoke = _load_tool("smoke_check_tarball")
        tar_path = tmp_path / "demo-2.0.0-all.tar.gz"
        files = {
            ".drifox-plugin/plugin.json": '{"name": "demo", "version": "1.0.0"}',
            "main.py": "X = 1\n",
        }
        with tarfile.open(tar_path, "w:gz") as tf:
            for name, content in files.items():
                data = content.encode("utf-8")
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mtime = 0
                tf.addfile(info, io.BytesIO(data))
        ok, errors, _warnings = smoke.smoke_check(tar_path)
        assert not ok, "manifest 版本与文件名不一致必须拒绝"

class TestCompiledExtensionSubmodule:
    """编译扩展子模块（lxml.etree 等 .so/.pyd）不得被误判为缺子模块。

    2026-11-06 file-designer CI 事故：三平台包都含 lxml/etree.cpython-314-*.so，
    但门禁只按 .py / 包目录 / __init__ 重导出判定，全部判成「lxml 已 vendored
    但缺 etree」，strict-deps 直接拒绝发布。
    """

    def _build(self, tmp_path: Path, members: dict[str, bytes], tag: str) -> Path:
        tar_path = tmp_path / f"ext-1.0.0-{tag}.tar.gz"
        with tarfile.open(tar_path, "w:gz") as tf:
            for name, data in members.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mtime = 0
                tf.addfile(info, io.BytesIO(data))
        return tar_path

    @pytest.mark.parametrize("ext_name,plat", [
        ("etree.cpython-314-x86_64-linux-gnu.so", "linux"),
        ("etree.cpython-314-darwin.so", "darwin"),
        ("etree.cp314-win_amd64.pyd", "win32"),
        ("etree.abi3.so", "linux"),
    ])
    def test_accepts_compiled_extension(self, tmp_path, ext_name, plat):
        smoke = _load_tool("smoke_check_tarball")
        tar_path = self._build(tmp_path, {
            ".drifox-plugin/plugin.json": b'{"name": "ext", "version": "1.0.0"}',
            "main.py": b"from lxml import etree\n\nprint(etree)\n",
            "deps/lxml/__init__.py": b"# lxml init, no explicit etree export\n",
            "deps/lxml/" + ext_name: b"\x7fELF",
        }, plat)
        ok, errors, _ = smoke.smoke_check(tar_path)
        assert ok, f"编译扩展被误杀: {errors}"

    def test_rejects_when_extension_really_missing(self, tmp_path):
        """真缺 etree 时仍必须拦住，不能因为放宽判定变成一律放行"""
        smoke = _load_tool("smoke_check_tarball")
        tar_path = self._build(tmp_path, {
            ".drifox-plugin/plugin.json": b'{"name": "ext", "version": "1.0.0"}',
            "main.py": b"from lxml import etree\n\nprint(etree)\n",
            "deps/lxml/__init__.py": b"# empty shell\n",
        }, "all")
        ok, errors, _ = smoke.smoke_check(tar_path)
        assert not ok, "真缺子模块的包必须被拒绝"
        assert any("缺 etree" in e for e in errors)

    def test_similar_extension_name_does_not_count(self, tmp_path):
        """etree_extra.so 不能顶替 etree"""
        smoke = _load_tool("smoke_check_tarball")
        tar_path = self._build(tmp_path, {
            ".drifox-plugin/plugin.json": b'{"name": "ext", "version": "1.0.0"}',
            "main.py": b"from lxml import etree\n",
            "deps/lxml/__init__.py": b"",
            "deps/lxml/etree_extra.cpython-314-darwin.so": b"\x7fELF",
        }, "all")
        ok, errors, _ = smoke.smoke_check(tar_path)
        assert not ok
        assert any("缺 etree" in e for e in errors)


class TestDeclaredDepsPresent:
    """声明的 pip 依赖必须真的在包内。

    2026-11 desktop-automation 事故：manifest 只写了 pyobjc-framework-Quartz
    和 ApplicationServices，漏了它们共同依赖的 pyobjc-core。逐包兜底路径用
    pip --no-deps，不会自动补传递依赖，于是打出「有 Quartz 但 import objc
    直接失败」的包，CI 全绿。构建机无法真实 import（跨平台二进制），
    所以靠 top_level.txt 静态校验模块落点。
    """

    MANIFEST = {
        "name": "demo",
        "version": "1.0.1",
        "dependencies": {
            "pip": {
                "default": ["pynput==1.8.2"],
                "darwin": ["pyobjc-core==11.1", "pyobjc-framework-Quartz==11.1"],
            }
        },
    }

    def _build(self, tmp_path: Path, with_core: bool) -> Path:
        import json as _json

        files = {
            ".drifox-plugin/plugin.json": _json.dumps(self.MANIFEST),
            "deps/pynput/_util/darwin.py": "import objc\n",
            "deps/pynput/__init__.py": "",
            "deps/pynput-1.8.2.dist-info/top_level.txt": "pynput\n",
            "deps/Quartz/__init__.py": "import objc\n",
            "deps/pyobjc_framework_quartz-11.1.dist-info/top_level.txt": "Quartz\n",
            "deps/pyobjc_core-11.1.dist-info/top_level.txt": "objc\n",
        }
        if with_core:
            files["deps/objc/__init__.py"] = ""
        path = tmp_path / "demo-1.0.1-darwin.tar.gz"
        with tarfile.open(path, "w:gz") as tf:
            for n, c in files.items():
                data = c.encode()
                info = tarfile.TarInfo(n)
                info.size = len(data)
                info.mtime = 0
                tf.addfile(info, io.BytesIO(data))
        return path

    def test_rejects_missing_transitive_dep(self, tmp_path):
        smoke = _load_tool("smoke_check_tarball")
        ok, errors, _ = smoke.smoke_check(self._build(tmp_path, with_core=False))
        assert not ok, "manifest 声明了 pyobjc-core 但包内无 objc，必须拒绝"
        assert any("pyobjc_core" in e or "pyobjc-core" in e for e in errors), errors

    def test_accepts_when_dep_present(self, tmp_path):
        smoke = _load_tool("smoke_check_tarball")
        ok, errors, _ = smoke.smoke_check(self._build(tmp_path, with_core=True))
        assert ok, f"依赖齐全却被误杀: {errors}"

class TestSmokeGateFailClosed:
    """门禁不可用时必须拒绝发布，不能静默放行"""

    def test_missing_smoke_module_blocks_release(self, tmp_path, monkeypatch):
        builder = _load_tool("build_plugin_tarballs")
        # 模拟门禁模块不可用：直接改原 sys.modules 里的那一项。
        # 不能用 setattr(sys, "modules", {**sys.modules}) 换整个 dict —— CPython
        # 的 import 仍从旧 dict 取已缓存模块，写入新 dict 的 None 不生效，
        # 用例会误走到 smoke_check 而不是门禁缺失分支（2026-11-06 实测）。
        monkeypatch.setitem(sys.modules, "smoke_check_tarball", None)

        entry = {"default": {"url": "https://example.com/x.tar.gz", "sha256": "0" * 64}}
        kept, failures = builder._run_smoke_checks("demo", entry, tmp_path)

        assert kept == {}, "门禁不可用时不能放行任何包"
        assert failures, "门禁不可用必须记录失败原因"
        assert any("门禁" in f for f in failures)


class TestSmokeStarReexport:
    """2026-11-13 gateway-discord 事故：discord.py 2.7.1 的 __init__.py
    全用 `from .flags import *` 星号重导出，门禁不认星号导致误杀正常包。
    修后：星号目标模块的定义/导入/__all__ 必须被跟进，真缺失仍要拒绝。"""

    def _build(self, tmp_path: Path, flags_body: str) -> Path:
        tar_path = tmp_path / "starplug-1.0.0-all.tar.gz"
        files = {
            ".drifox-plugin/plugin.json": '{"name": "starplug", "version": "1.0.0"}',
            "main.py": "from discord import Intents\n\nprint(Intents)\n",
            "deps/discord/__init__.py": "from .client import *\nfrom .flags import *\n",
            "deps/discord/flags.py": flags_body,
        }
        with tarfile.open(tar_path, "w:gz") as tf:
            for name, content in files.items():
                data = content.encode("utf-8")
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mtime = 0
                tf.addfile(info, io.BytesIO(data))
        return tar_path

    def test_accepts_class_defined_in_star_target(self, tmp_path):
        """星号目标模块里定义的 class 必须被认出（discord.py 事故形态）"""
        smoke = _load_tool("smoke_check_tarball")
        ok, errors, _ = smoke.smoke_check(
            self._build(tmp_path, "class Intents:\n    pass\n")
        )
        assert ok, f"星号重导出的正常包被误杀: {errors}"

    def test_accepts_symbol_via_init_all_in_star_target(self, tmp_path):
        """星号目标用 __all__ 列出符号也算存在"""
        smoke = _load_tool("smoke_check_tarball")
        ok, errors, _ = smoke.smoke_check(
            self._build(tmp_path, '__all__ = ["Intents"]\n')
        )
        assert ok, f"__all__ 声明的星号导出被误杀: {errors}"

    def test_still_rejects_when_star_target_lacks_symbol(self, tmp_path):
        """星号目标里真没有该符号时仍必须拒绝（防止修成一律放行）"""
        smoke = _load_tool("smoke_check_tarball")
        ok, errors, _ = smoke.smoke_check(
            self._build(tmp_path, "class SomethingElse:\n    pass\n")
        )
        assert not ok, "星号目标缺符号的坏包必须被拒绝"
        assert any("Intents" in e for e in errors)


@pytest.mark.parametrize(("different", "platform_spec", "merged"), [
    (False, False, True), (True, False, False), (False, True, False),
])
def test_cross_platform_python_dependencies(tmp_path, monkeypatch, different, platform_spec, merged):
    """同名纯 Python 模块可能包含平台差异，平台专属声明也必须保留。"""
    import subprocess
    import zipfile

    builder = _load_tool("build_plugin_tarballs")
    def download(specs, wheel_dir, tags, index_url, python_cmd):
        with zipfile.ZipFile(wheel_dir / "demo.whl", "w") as wheel:
            content = "win" if different and tags == ["win_amd64"] else "all"
            wheel.writestr("demo/__init__.py", content)
        return subprocess.CompletedProcess([], 0)

    monkeypatch.setattr(builder, "_pip_download", download)
    specs = {"default": ["demo"]}
    if platform_spec:
        specs["linux"] = ["extra"]
    result, missing = builder.fetch_deps_via_pip(
        {"dependencies": {"pip": specs}}, list(builder.PLATFORMS), tmp_path
    )
    assert not missing
    assert set(result) == ({"default"} if merged else set(builder.PLATFORMS))


def test_marketplace_detects_install_metadata_drift():
    generator = _load_tool("generate_marketplace")
    entry = {"name": "demo", "version": "1.0.0", "platforms": ["linux"]}
    old = dict(entry, platforms=["win32"])
    diffs = generator.check_consistency({"plugins": [entry]}, {"plugins": [old, old]})
    assert any("platforms" in diff for diff in diffs)
    assert any("重复" in diff for diff in diffs)


class TestPublishIsolationAndPrune:
    """发布脚本单点失败不能阻断其它包，也不能把未上传/冲突资产留在索引里"""

    def test_conflict_does_not_block_other_plugins(self, tmp_path, monkeypatch):
        pub = _load_tool("publish_plugin_tarballs")
        # 构造两个插件各两个平台：alpha 平台冲突+上传异常，beta 正常上传
        idx = {
            "generated_at": "t",
            "repo": "owner/repo",
            "plugins": {
                "alpha": {
                    "version": "1.0.1",
                    "tarball": {
                        "win32": {"url": "https://github.com/o/r/releases/download/plugin-alpha-v1.0.1/alpha-1.0.1-win32.tar.gz", "sha256": "local", "size": 1},
                        "darwin": {"url": "https://github.com/o/r/releases/download/plugin-alpha-v1.0.1/alpha-1.0.1-darwin.tar.gz", "sha256": "local2", "size": 1},
                    },
                },
                "beta": {
                    "version": "2.0.1",
                    "tarball": {
                        "default": {"url": "https://github.com/o/r/releases/download/plugin-beta-v2.0.1/beta-2.0.1-all.tar.gz", "sha256": "beta-local", "size": 1},
                    },
                },
            },
        }
        monkeypatch.setattr(pub, "DIST_DIR", tmp_path / "dist")
        monkeypatch.setattr(pub, "INDEX_PATH", tmp_path / "dist" / "tarball_index.json")
        monkeypatch.setattr(pub, "parse_remote", lambda: ("o", "r", "tok"))
        (tmp_path / "dist" / "alpha").mkdir(parents=True)
        (tmp_path / "dist" / "beta").mkdir(parents=True)
        for fn in ("alpha-1.0.1-win32.tar.gz", "alpha-1.0.1-darwin.tar.gz", "beta-2.0.1-all.tar.gz"):
            (tmp_path / "dist" / fn.split("/", 1)[0]).mkdir(parents=True, exist_ok=True)
        (tmp_path / "dist" / "alpha" / "alpha-1.0.1-win32.tar.gz").write_bytes(b"win-local")
        (tmp_path / "dist" / "alpha" / "alpha-1.0.1-darwin.tar.gz").write_bytes(b"mac-local")
        (tmp_path / "dist" / "beta" / "beta-2.0.1-all.tar.gz").write_bytes(b"beta-local")
        pub.INDEX_PATH.write_text(__import__("json").dumps(idx), encoding="utf-8")

        def fake_release(owner, repo, tag, name, version, token):
            return {"upload_url": f"https://uploads.example/{tag}", "assets": [
                {"name": "alpha-1.0.1-win32.tar.gz", "digest": "sha256:" + "0" * 64},
            ] if name == "alpha" else []}

        uploaded = []

        def fake_upload(upload_url, file_path, token):
            if file_path.name == "alpha-1.0.1-darwin.tar.gz":
                raise RuntimeError("network boom")
            uploaded.append((upload_url, file_path.name))

        monkeypatch.setattr(pub, "ensure_release", fake_release)
        monkeypatch.setattr(pub, "upload_asset", fake_upload)
        monkeypatch.setattr("sys.argv", ["publish_plugin_tarballs.py"])

        rc = pub.main()
        assert rc == 1, "存在冲突/异常时发布脚本仍须标红返回 1（不能假绿灯）"
        # beta 未受 alpha 冲突与网络异常影响而正常上传；冲突项与异常项均未上报为成功
        assert uploaded == [
            ("https://uploads.example/plugin-beta-v2.0.1", "beta-2.0.1-all.tar.gz")
        ]

        pruned = __import__("json").loads(pub.INDEX_PATH.read_text(encoding="utf-8"))
        assert pruned["repo"] == "owner/repo", "回写索引须保留顶层元信息"
        # alpha 两个平台都失败：从索引中彻底移除（留给 generate 保留旧值或回落源码）
        assert "alpha" not in pruned["plugins"]
        assert set(pruned["plugins"]["beta"]["tarball"]) == {"default"}


    def test_partial_platform_keeps_only_verified_platforms(self, tmp_path, monkeypatch):
        pub = _load_tool("publish_plugin_tarballs")
        idx = {"generated_at": "t", "plugins": {
            "multi": {"version": "0.2.0", "tarball": {
                "win32": {"url": r"https://github.com/o/r/releases/download/plugin-multi-v0.2.0/multi-0.2.0-win32.tar.gz", "sha256": "w"},
                "darwin": {"url": r"https://github.com/o/r/releases/download/plugin-multi-v0.2.0/multi-0.2.0-darwin.tar.gz", "sha256": "d"},
            }}
        }}
        monkeypatch.setattr(pub, "DIST_DIR", tmp_path / "dist")
        monkeypatch.setattr(pub, "INDEX_PATH", tmp_path / "dist" / "tarball_index.json")
        monkeypatch.setattr(pub, "parse_remote", lambda: ("o", "r", "tok"))
        (tmp_path / "dist" / "multi").mkdir(parents=True)
        # win32 文件缺失（例如该平台 build job 失败），只有 darwin 存在
        (tmp_path / "dist" / "multi" / "multi-0.2.0-darwin.tar.gz").write_bytes(b"mac")
        pub.INDEX_PATH.write_text(__import__("json").dumps(idx), encoding="utf-8")
        monkeypatch.setattr(pub, "ensure_release", lambda *a: {"upload_url": "https://up/x", "assets": []})
        monkeypatch.setattr(pub, "upload_asset", lambda *a: None)
        monkeypatch.setattr("sys.argv", ["publish_plugin_tarballs.py"])

        assert pub.main() == 1
        pruned = __import__("json").loads(pub.INDEX_PATH.read_text(encoding="utf-8"))
        assert set(pruned["plugins"]["multi"]["tarball"]) == {"darwin"}


class TestGenerateWithoutStaleTarball:
    """plugin.json 升版但 tarball 未发布成功时：不挂旧 URL、不写混合清单、不卡后续校验"""

    def _entry_env(self, tmp_path, monkeypatch, mp_version, tb_ver):
        generator = _load_tool("generate_marketplace")
        pdir = tmp_path / "plugins" / "demo"
        (pdir / ".drifox-plugin").mkdir(parents=True)
        (pdir / ".drifox-plugin" / "plugin.json").write_text(
            '{"name": "demo", "version": "%s", "description": "d"}' % mp_version,
            encoding="utf-8",
        )
        mp_file = tmp_path / "marketplace.json"
        mp_file.write_text(__import__("json").dumps({
            "name": "drifox-official", "plugins": [{
                "name": "demo", "version": mp_version, "description": "d",
                "tarball": {"darwin": {
                    "url": f"https://github.com/o/r/releases/download/plugin-demo-v{tb_ver}/demo-{tb_ver}-darwin.tar.gz",
                    "sha256": "ab" * 32, "size": 10,
                }},
            }]
        }, indent=4) + "\n", encoding="utf-8")

        # 指向临时目录，无本地 dist 索引
        monkeypatch.setattr(generator, "PLUGINS_DIR", tmp_path / "plugins")
        monkeypatch.setattr(generator, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(generator, "MARKETPLACE_PATH", mp_file)
        monkeypatch.setattr(generator, "TARBALL_INDEX_PATH", tmp_path / "dist" / "tarball_index.json")
        monkeypatch.setattr(generator, "DOWNLOADS_CACHE_PATH", tmp_path / "empty_dl.json")
        monkeypatch.setattr(generator, "load_existing_tarballs", generator.load_existing_tarballs)
        return generator, mp_file

    def test_stale_tarball_omitted_and_check_passes(self, tmp_path, monkeypatch):
        generator, mp_file = self._entry_env(tmp_path, monkeypatch, "0.1.3", "0.1.1")
        assert generator.main([]) == 0, "升版暂未回填 tarball 时 main 不得拒绝写出"
        written = __import__("json").loads(mp_file.read_text(encoding="utf-8"))["plugins"][0]
        assert written["version"] == "0.1.3"
        assert "tarball" not in written, "旧版本 tarball URL 绝不能挂在新版本清单条目上"
        assert generator.main(["--check"]) == 0, "写出后 --check（validate.yml 门禁）必须一致通过"

    def test_matching_tarball_is_kept(self, tmp_path, monkeypatch):
        """正向对照：版本一致时不误删 tarball"""
        generator, mp_file = self._entry_env(tmp_path, monkeypatch, "0.1.3", "0.1.3")
        assert generator.main([]) == 0
        written = __import__("json").loads(mp_file.read_text(encoding="utf-8"))["plugins"][0]
        assert "darwin" in (written.get("tarball") or {}), "同版本 tarball 必须保留"



def test_empty_local_dependency_folder_uses_backup(tmp_path):
    builder = _load_tool("build_plugin_tarballs")
    plugin = _make_plugin(tmp_path)
    local = plugin / "deps"
    cache = local / "mss" / "__pycache__"
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "sample.pyc").write_bytes(b"cache")
    backup = tmp_path / "backup"
    deps = backup / plugin.name / "deps"
    deps.mkdir(parents=True)
    assert builder.resolve_deps_dir(plugin, backup) == (None, "")
    (deps / "library.py").touch()
    assert builder.resolve_deps_dir(plugin, backup) == (deps, "backup")
    (local / "library.py").touch()
    assert builder.resolve_deps_dir(plugin, backup) == (local, "local")
