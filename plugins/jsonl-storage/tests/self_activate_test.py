"""验证 JSONL 按本插件配置自激活，不影响引擎注册。"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_self_activation():
    from storages.jsonl_storage import register

    for enabled, accepted in ((True, True), (False, True), (None, True), (True, False)):
        registry = MagicMock()
        registry.set_active.return_value = accepted
        read = MagicMock(side_effect=lambda k: enabled if k == "enabled" else "") if enabled is not None else None
        sdk = MagicMock()
        sdk.caps_for.return_value = read
        with patch.dict(sys.modules, {"drifox_zero.sdk": sdk}):
            register(registry)
        registry.register.assert_called_once()
        sdk.caps_for.assert_called_with("plugin.config.read", plugin="jsonl-storage", surface="tool")
        if read:
            read.assert_called_with("enabled")
        if enabled:
            registry.set_active.assert_called_once_with("jsonl")
        else:
            registry.set_active.assert_not_called()


if __name__ == "__main__":
    test_self_activation()
    print("SELF-ACTIVATE TESTS PASS")
