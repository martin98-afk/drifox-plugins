# -*- coding: utf-8 -*-
"""codex-proxy-provider 插件离线测试（纯 stdlib + 本地桩，不触网）。

运行：python -m unittest discover -s plugins/codex-proxy-provider/tests -v
或直接：python plugins/codex-proxy-provider/tests/test_codex_proxy.py
"""

from __future__ import annotations

import importlib.util
import json
import sys
import types
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from unittest import mock

_PLUGIN_ROOT = Path(__file__).resolve().parents[1]
_PROVIDER_FILE = _PLUGIN_ROOT / "providers" / "codex_proxy.py"
_ROUTER_FILE = _PLUGIN_ROOT / "model_adapters" / "codex_proxy_router.py"


def _install_sdk_stub() -> None:
    """注入最小 drifox_zero.sdk 桩，避免测试依赖宿主运行时。"""
    if "drifox_zero" in sys.modules and "drifox_zero.sdk" in sys.modules:
        return

    @dataclass
    class ProviderDef:
        name: str
        icon: str = ""
        icon_dir: str = ""
        icon_dir_light: str = ""
        api_url: str = ""
        preset_urls: list = field(default_factory=list)
        auth_type: str = "bearer"
        default_model: str = ""
        default_params: dict = field(default_factory=dict)
        register_url: str = ""
        models: list = field(default_factory=list)
        family: str = ""
        capabilities: dict = field(default_factory=dict)
        model_capabilities: dict = field(default_factory=dict)
        balance_fetcher: object = None
        coding_plan_fetcher: object = None
        usage_semantics: str = ""

        def to_default_config(self):
            cfg = {
                "API_URL": self.api_url,
                "API_KEY": "",
                "模型名称": self.default_model,
                "认证方式": self.auth_type,
            }
            cfg.update(self.default_params)
            return cfg

    @dataclass
    class ProtocolFlags:
        is_gemini: bool = False
        requires_reasoning_content: bool = False
        use_responses_api: bool = False
        serializer_id: str = "openai"
        protocol: str = "openai"
        replay_reasoning_text: bool = False
        extra: dict = field(default_factory=dict)

    pkg = types.ModuleType("drifox_zero")
    pkg.__path__ = []
    sdk = types.ModuleType("drifox_zero.sdk")
    sdk.ProviderDef = ProviderDef
    sdk.ProtocolFlags = ProtocolFlags
    sys.modules["drifox_zero"] = pkg
    sys.modules["drifox_zero.sdk"] = sdk


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _FakeResp:
    def __init__(self, payload, status=200):
        self.status = status
        self._raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._raw


class _FakeRegistry:
    def __init__(self):
        self.providers = []
        self.adapters = []

    def register(self, obj):
        if hasattr(obj, "matches"):
            self.adapters.append(obj)
        else:
            self.providers.append(obj)


class CodexProxyProviderTests(unittest.TestCase):
    def setUp(self):
        _install_sdk_stub()
        self.provider = _load_module("codex_proxy_test_provider", _PROVIDER_FILE)
        self.router = _load_module("codex_proxy_test_router", _ROUTER_FILE)

    def _register_def(self):
        reg = _FakeRegistry()
        self.provider.register(reg)
        self.assertEqual(len(reg.providers), 1)
        return reg.providers[0]

    def test_provider_definition_shape(self):
        pd = self._register_def()
        self.assertEqual(pd.name, "朗坤 Codex")
        self.assertEqual(pd.api_url, "https://cpr.xn--tfs387a.xn--fiqs8s/v1")
        self.assertEqual(pd.auth_type, "bearer")
        self.assertEqual(pd.default_model, "gpt-6.3-astra")
        self.assertIn("最大Token", pd.default_params)
        self.assertIn("最大输出", pd.default_params)
        self.assertNotIn("codex-auto-review", pd.models)
        self.assertEqual(len(pd.models), 7)
        self.assertTrue(Path(pd.icon_dir).is_dir())
        self.assertTrue((Path(pd.icon_dir) / "codex-proxy.svg").is_file())
        self.assertTrue((Path(pd.icon_dir_light) / "codex-proxy.svg").is_file())
        default_cfg = pd.to_default_config()
        self.assertEqual(default_cfg["模型名称"], "gpt-6.3-astra")

    def test_router_scoping_and_protocol_flags(self):
        reg = _FakeRegistry()
        self.router.register(reg)
        adapter = reg.adapters[0]
        good = {"API_URL": "https://cpr.xn--tfs387a.xn--fiqs8s/v1", "模型名称": "gpt-6-sol"}
        self.assertGreater(adapter.matches(good), 1)
        flags = adapter.protocol_flags(good)
        self.assertEqual(flags.protocol, "responses")
        self.assertTrue(flags.use_responses_api)
        self.assertEqual(flags.extra.get("transport"), "openai_responses")

        # 中文域名同样命中
        unicode_url = {"API_URL": "https://cpr.朗坤.中国/v1", "模型名称": "gpt-6.3-astra"}
        self.assertGreater(adapter.matches(unicode_url), 1)

        # 同名模型在其他服务商不能被劫走
        other = {"API_URL": "https://api.openai.com/v1", "模型名称": "gpt-6-sol"}
        self.assertEqual(adapter.matches(other), 0)
        self.assertEqual(adapter.matches({"API_URL": "", "模型名称": "gpt-6-sol"}), 0)  # family 未标也不误伤

    def test_fetch_models_filters_internal_and_uses_base_url(self):
        def fake_open(req, timeout=0):
            self.assertEqual(req.headers.get("Authorization"), "Bearer sk_-abc")
            self.assertEqual(req.full_url, "https://example.invalid/custom/v1/models")
            return _FakeResp(
                {
                    "data": [
                        {"id": "gpt-6.3-astra"},
                        {"id": "codex-auto-review"},
                        {"id": "gpt-6"},
                    ]
                }
            )

        with mock.patch("urllib.request.build_opener") as bo:
            opener = mock.Mock()
            opener.open.side_effect = fake_open
            bo.return_value = opener
            models = self.provider._fetch_models(
                {"API_URL": "https://example.invalid/custom/v1/", "API_KEY": " sk_-abc "}
            )
        self.assertEqual(models, ["gpt-6.3-astra", "gpt-6"])

    def test_fetch_models_raises_clear_error_on_401(self):
        import urllib.error

        with mock.patch("urllib.request.build_opener") as bo:
            opener = mock.Mock()
            opener.open.side_effect = urllib.error.HTTPError(
                "https://x/v1/models", 401, "Unauthorized", hdrs=None, fp=None
            )
            bo.return_value = opener
            with self.assertRaisesRegex(RuntimeError, "API Key 无效"):
                self.provider._fetch_models({"API_KEY": "bad"})

    def test_balance_uses_daily_remaining_and_unit(self):
        sample = {
            "unit": "USD",
            "daily": {
                "total": "1000",
                "used": "0.1743432",
                "remaining": "999.82",
                "resetsAt": "2099-01-01T00:00:00Z",
            },
            "weekly": {"total": None, "used": "3.5", "remaining": None},
        }
        with mock.patch("urllib.request.build_opener") as bo:
            opener = mock.Mock()
            opener.open.return_value = _FakeResp(sample)
            bo.return_value = opener
            result = self.provider._fetch_lk_balance({"API_KEY": "sk_-x"})
        self.assertEqual(result["currency"], "$")
        self.assertAlmostEqual(result["balance"], 999.82)
        self.assertIn("今日剩余配额", result["provider"])
        self.assertIn("朗坤 Codex", result["provider"])

    def test_balance_edge_cases_nil_key_unlimited_and_http_error(self):
        self.assertIsNone(self.provider._fetch_lk_balance({"API_KEY": ""}))
        with mock.patch("urllib.request.build_opener") as bo:
            opener = mock.Mock()
            opener.open.return_value = _FakeResp(
                {"unit": "CNY", "daily": {"total": None, "remaining": None, "used": "1"}}
            )
            bo.return_value = opener
            self.assertIsNone(self.provider._fetch_lk_balance({"API_KEY": "sk"}))

        import urllib.error

        with mock.patch("urllib.request.build_opener") as bo:
            opener = mock.Mock()
            opener.open.side_effect = urllib.error.HTTPError(
                "https://x/v1/usage", 401, "Unauthorized", hdrs=None, fp=None
            )
            bo.return_value = opener
            out = self.provider._fetch_lk_balance({"API_KEY": "bad"})
            self.assertTrue(out.get("hide"))
            self.assertIn("401", out["tooltip"])

    def test_fallback_import_against_real_host_provider_registry(self):
        """模拟宿主没有 drifox_zero 包：应回退 import 真实 app.plugins 里的 ProviderDef。"""
        host_root = Path(r"D:/work/DriFox")
        pr_file = host_root / "app/plugins/registries/provider_registry.py"
        ma_file = host_root / "app/plugins/contracts/model_adapter.py"
        if not pr_file.is_file() or not ma_file.is_file():
            self.skipTest("本机未检出 DriFox 宿主源码")

        # 用最小假包映射 app.plugins.*，避免拉起 Qt 主程序
        fake_pkgs = {
            "app": host_root / "app",
            "app.plugins": host_root / "app/plugins",
            "app.plugins.registries": host_root / "app/plugins/registries",
            "app.plugins.contracts": host_root / "app/plugins/contracts",
        }
        saved = {}
        for k in list(sys.modules):
            if (
                k == "drifox_zero"
                or k.startswith("drifox_zero.")
                or k in fake_pkgs
                or k in (
                    "app.plugins.registries.provider_registry",
                    "app.plugins.contracts.model_adapter",
                )
            ):
                saved[k] = sys.modules[k]

        try:
            # 故意塞入 None 令 `import drifox_zero.sdk` 立即抛 ImportError
            sys.modules["drifox_zero"] = None
            sys.modules["drifox_zero.sdk"] = None
            for pkg_name, pkg_path in fake_pkgs.items():
                m = types.ModuleType(pkg_name)
                m.__path__ = [str(pkg_path)]
                sys.modules[pkg_name] = m

            spec_pr = importlib.util.spec_from_file_location(
                "app.plugins.registries.provider_registry", pr_file
            )
            mod_pr = importlib.util.module_from_spec(spec_pr)
            sys.modules["app.plugins.registries.provider_registry"] = mod_pr
            spec_pr.loader.exec_module(mod_pr)

            spec_ma = importlib.util.spec_from_file_location(
                "app.plugins.contracts.model_adapter", ma_file
            )
            mod_ma = importlib.util.module_from_spec(spec_ma)
            sys.modules["app.plugins.contracts.model_adapter"] = mod_ma
            spec_ma.loader.exec_module(mod_ma)

            # 重新从磁盘加载两个插件文件（清掉顶层缓存）
            for name in list(sys.modules):
                if name.startswith(("codex_proxy_test_provider_fb", "codex_proxy_test_router_fb")):
                    sys.modules.pop(name, None)
            prov_fb = _load_module(
                "codex_proxy_test_provider_fb", _PROVIDER_FILE
            )
            rout_fb = _load_module(
                "codex_proxy_test_router_fb", _ROUTER_FILE
            )
            self.assertIs(prov_fb.ProviderDef, mod_pr.ProviderDef)
            self.assertIs(rout_fb.ProtocolFlags, mod_ma.ProtocolFlags)

            reg = _FakeRegistry()
            prov_fb.register(reg)
            rout_fb.register(reg)
            pd = reg.providers[0]
            self.assertEqual(pd.name, "朗坤 Codex")
            default_cfg = pd.to_default_config()
            self.assertEqual(default_cfg["模型名称"], "gpt-6.3-astra")
            self.assertEqual(default_cfg["认证方式"], "bearer")
            flags = reg.adapters[0].protocol_flags(default_cfg)
            self.assertTrue(flags.use_responses_api)
        finally:
            for k in list(sys.modules):
                if (
                    k in fake_pkgs
                    or k == "drifox_zero"
                    or k.startswith("drifox_zero.")
                    or k.startswith("codex_proxy_test_provider_fb")
                    or k.startswith("codex_proxy_test_router_fb")
                    or k in (
                        "app.plugins.registries.provider_registry",
                        "app.plugins.contracts.model_adapter",
                    )
                ):
                    sys.modules.pop(k, None)
            sys.modules.update(saved)
            _install_sdk_stub()


if __name__ == "__main__":
    unittest.main()
