# -*- coding: utf-8 -*-
"""
dsh_plugin_self_test — 插件自检（源自 dsh-super-injector dev_self_test 降级）

校验目标插件的目录结构完整性：
- .drifox-plugin/plugin.json 存在且为合法 JSON（含 name/version/components 必填字段）
- 已启用的组件有对应入口
- README.md 存在

纯标准库实现，无第三方依赖。
"""

import json
from pathlib import Path

from drifox_zero.sdk import ToolResult

_REQUIRED_MANIFEST_KEYS = ("name", "description", "version", "components")

_SELF_TEST_SCHEMA = {
    "type": "function",
    "function": {
        "name": "dsh_plugin_self_test",
        "description": (
            "校验插件目录结构完整性：manifest 存在且合法、组件入口和 README.md 齐备。"
            "target 为空时自检当前插件（dsh-super-injector）。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "description": "要自检的插件目录（绝对路径或相对 workdir）；缺省自检当前插件",
                },
            },
        },
    },
}


def _check_plugin(plugin_dir: Path) -> tuple[list[str], list[str]]:
    """返回 (ok_lines, problem_lines)。"""
    ok: list[str] = []
    problems: list[str] = []

    manifest_path = plugin_dir / ".drifox-plugin" / "plugin.json"
    if not manifest_path.exists():
        problems.append("✗ .drifox-plugin/plugin.json 不存在")
    else:
        ok.append("✓ .drifox-plugin/plugin.json 存在")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict):
                return ok, ["✗ plugin.json 顶层必须是对象"]
            ok.append("✓ manifest 为合法 JSON")
            missing = [k for k in _REQUIRED_MANIFEST_KEYS if k not in manifest]
            if missing:
                problems.append(f"✗ manifest 缺少必填字段: {', '.join(missing)}")
            else:
                ok.append("✓ manifest 必填字段齐备（name/description/version/components）")
            components = manifest.get("components", {})
            if not isinstance(components, dict):
                problems.append("✗ components 必须是对象")
            else:
                for key, pattern in {
                    "skills": "skills/*/SKILL.md", "commands": "commands/*.md",
                    "agents": "agents/*.md", "ui": "ui/__init__.py",
                    "mcp": ".mcp.json", "lsp": ".lsp.json",
                }.items():
                    if components.get(key) and not any(p.is_file() for p in plugin_dir.glob(pattern)):
                        problems.append(f"✗ 已启用 {key}，请补齐 {pattern} 或关闭对应开关")
                if components.get("tools") and not (
                    any(p.is_file() and not p.name.startswith("_") for p in (plugin_dir / "tools").glob("*.py"))
                    or (plugin_dir / f"{plugin_dir.name}.py").is_file()
                ):
                    problems.append("✗ 已启用 tools，缺少工具入口 tools/*.py")
        except (OSError, ValueError) as e:
            problems.append(f"✗ manifest 不是合法 JSON: {e}")

    if (plugin_dir / "README.md").is_file():
        ok.append("✓ README.md 存在")
    else:
        problems.append("✗ README.md 不存在")

    return ok, problems


def _self_test_impl(tool_ctx, **kwargs):
    workdir = tool_ctx.get("workdir") or str(Path.cwd())
    target = kwargs.get("target") or ""
    plugin_dir = (
        Path(target) if target else Path(__file__).resolve().parent.parent
    )
    if not plugin_dir.is_absolute():
        plugin_dir = Path(workdir) / plugin_dir

    lines = [f"# dsh_plugin_self_test — 插件自检: {plugin_dir}"]
    if not plugin_dir.is_dir():
        return ToolResult(False, error=f"目标不是目录: {plugin_dir}")

    ok, problems = _check_plugin(plugin_dir)
    lines.extend(ok)
    if problems:
        lines.extend(problems)
        return ToolResult(False, error="\n".join(lines))
    lines.append("结论：结构完整 ✓")
    return ToolResult(True, content="\n".join(lines))


def register(registry):
    """工具插件化注册入口（PluginToolLoader 调用）"""
    registry.register(
        "dsh_plugin_self_test",
        _SELF_TEST_SCHEMA,
        impl=_self_test_impl,
        danger="safe",
        icon="check",
        cn_name="插件自检",
        group="dsh-super-injector",
        description="校验插件目录结构与 manifest 完整性",
    )
