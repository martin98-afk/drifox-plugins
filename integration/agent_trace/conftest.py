"""使用宿主测试环境，按原 Python 包名加载独立仓库中的插件。"""

import importlib.util
import sys
from pathlib import Path

from tests._desktop_isolation import isolate_desktop

isolate_desktop()

root = Path(__file__).resolve().parents[2] / "plugins" / "agent-trace"
spec = importlib.util.spec_from_file_location("plugins.agent_trace", root / "__init__.py")
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
