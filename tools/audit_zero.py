"""按当前桌面宿主检查市场插件的导入、旧接口和能力声明。不会执行社区插件。"""

from __future__ import annotations

import argparse
import ast
import os
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "plugins"
SKIP = {"tests", "test", "deps", "vendor", "node_modules", "__pycache__", "build", "dist", "venv", "site-packages"}
OLD_SDK = {"get_platform_manager", "get_group_history_store", "legacy_platform", "legacy_platforms"}
NON_RUNTIME = {"scripts", "skills", "assets", "docs", "examples", "resources"}


def sources(plugin: Path):
    for folder, dirs, files in os.walk(plugin):
        skip = SKIP | NON_RUNTIME if Path(folder) == plugin else SKIP
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in skip]
        for name in sorted(files):
            if name.endswith(".py"):
                yield Path(folder) / name


def legacy_calls(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "legacy":
                yield node.lineno, "pool.legacy"
            if node.func.attr == "get" and node.args and isinstance(node.args[0], ast.Constant):
                if node.args[0].value == "services":
                    yield node.lineno, "旧 services 字典"
        elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            if node.slice.value == "services":
                yield node.lineno, "旧 services 字典"


def imports(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and not node.level:
            for alias in node.names:
                yield node.lineno, node.module or "", alias.name
        elif isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name, ""


def audit(root, sdk, check=None):
    plugins = set()
    public = defaultdict(set)
    errors = []
    count = 0
    for manifest in sorted(root.glob("*/.drifox-plugin/plugin.json")):
        plugin = manifest.parents[1]
        owner = plugin.name
        plugins.add(owner)
        if any((plugin / "gateways").glob("*.py")):
            errors.append(f"{owner} 请通过 service.system-im:register_platform 注入平台")
        if check is not None:
            result = check(plugin)
            errors.extend(f"{owner} {message}" for message in result["errors"] + result["warnings"])
        for path in sources(plugin):
            count += 1
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            for line, message in legacy_calls(tree):
                errors.append(f"{path.relative_to(root)}:{line} {message}")
            for line, module, symbol in imports(tree):
                key = f"{module}.{symbol}" if symbol else module
                try:
                    if module == "drifox_zero.sdk" and symbol in OLD_SDK:
                        raise ImportError("旧平台接口")
                    if module == "drifox_zero.sdk" and symbol in sdk.__all__:
                        getattr(sdk, symbol)
                        public[owner].add(symbol)
                    elif module.partition(".")[0] in {"app", "plugins", "drifox_zero", "qfluentwidgets"}:
                        raise ImportError("未通过公开 SDK 导入或符号未导出")
                except Exception as exc:
                    errors.append(f"{path.relative_to(root)}:{line} {key} {exc}")

    print(f"插件 {len(plugins)}，运行代码 {count} 个文件，SDK 符号 {len(set().union(*public.values()))} 个")
    print(f"使用公开 SDK {len(public)}，未检测到宿主导入 {len(plugins - public.keys())}，违规 {len(errors)}")
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", type=Path, required=True, help="DriFox 主仓库根目录")
    host = parser.parse_args().host.resolve()
    if not (host / "drifox-zero/drifox_zero/sdk.py").is_file() or not (host / "plugins/__init__.py").is_file():
        parser.error("请指定包含 drifox-zero 和 plugins 的 DriFox 源码目录")
    sys.path[:0] = [str(host), str(host / "drifox-zero")]
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    with tempfile.TemporaryDirectory() as data:
        os.environ["DRIFOX_DATA_DIR"] = data
        from plugins.cli.plugin_contracts import capability_index, check_plugin
        from drifox_zero import sdk
        from PyQt5.QtWidgets import QApplication

        app = QApplication([])
        try:
            index = capability_index(ROOT)
            return audit(ROOT, sdk, lambda plugin: check_plugin(plugin, index))
        finally:
            app.quit()


if __name__ == "__main__":
    raise SystemExit(main())
