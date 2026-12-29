# -*- coding: utf-8 -*-
"""project-dashboard UI 组件入口 — 欢迎卡片「📊 项目看板」tab

render_func 始终返回可直接插入欢迎卡片的 HTML，不依赖图表脚本初始化。

数据采集全部异步（QThread）：首次打开显示「加载中」占位，
后台采集完成自动重渲染欢迎卡片，不阻塞 UI 主线程。
"""

import sys

from loguru import logger


def _get_project_root() -> str:
    """获取当前项目 git 根（返回 git toplevel，保证是 git 仓库）

    旧宿主未注入当前窗口的项目时，才通过 project.roots 获取候选目录。
    全部无效返回空串（调用方显示友好提示，不启动采集）。

    【修复】不再用 os.getcwd() 兜底：软件启动目录（源码根/exe 目录）
    本身可能是 git 仓库（如 D:/work/DriFox），会把启动目录误当项目根展示其 git 信息。
    """
    from drifox_zero.sdk import caps_for

    roots = caps_for("project.roots", plugin="project-dashboard", surface="ui")
    candidates = roots() if roots else ()
    # 【修复】移除 os.getcwd() 兜底：软件启动目录（源码根/exe 目录）本身可能是
    # git 仓库（如 D:/work/DriFox），会把启动目录误当项目根展示其 git 信息。
    # 全部候选无效时返回空串，由调用方显示"未检测到 git 项目"友好提示。
    seen = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        try:
            from .dashboard import find_git_root

            git_root = find_git_root(cand)
            if git_root:
                return git_root
        except Exception:
            pass
    return ""


def _render_welcome_tab(ctx: dict = None) -> str:
    """完整渲染、增量刷新均使用同一种 HTML 片段。"""
    from .dashboard import find_git_root
    from .render import render_dashboard, status_html

    context = ctx if isinstance(ctx, dict) else {}
    dark = context.get("is_dark", True)
    # 当前窗口有明确的上下文时，不能退回其他窗口的仓库。
    if "project_root" in context:
        candidate = context.get("project_root")
        root = find_git_root(candidate) if candidate else ""
    else:
        root = _get_project_root()
    if not root:
        return status_html("未检测到 Git 仓库", "请在当前窗口打开 Git 项目后再查看看板。", dark)

    from .collector import build_cache_key, get_collector

    collector = get_collector()
    cache_key = build_cache_key(root)
    data = collector.get_cached(cache_key)
    if data is None:
        collector.start(root, dark, cache_key)
        return status_html("正在采集项目数据…", "首次统计可能需要几秒，完成后会自动显示图表。", dark)
    if data.get("error"):
        return status_html("暂时无法生成看板", data["error"], dark)
    return render_dashboard(data, dark)


def register_ui(registry):
    """注册 project-dashboard 的 UI 组件"""
    # 清理旧子模块缓存（热重载兼容）
    prefix = "ui_plugin_project_dashboard."
    stale = [k for k in sys.modules if k.startswith(prefix)]
    for k in stale:
        del sys.modules[k]

    # 【不往 sys.path 塞 ui 目录】宿主 UIPluginRegistry 会把每个插件的 ui 目录
    # 逐个 sys.path.insert(0, ...)（后加载的排前面），本插件的 ui 目录会挤在其
    # 他插件之后 —— 此时任何顶层裸名导入（`import dashboard` /
    # `from collector import ...`）都可能解析到**别的插件**的同名文件。
    # 实测与 token-usage 撞车：两者都有 ui/collector.py，本插件拿到的是对方的
    # collector（build_cache_key 签名 () 而非 (project_root)），render_func 抛
    # TypeError 被宿主 _render_welcome_body 的 except 吞掉 → 回退渲染会话列表，
    # 表现为「切到项目看板 tab 却显示会话内容」。
    # 全部子模块改用相对导入（宿主按文件路径 spec 加载 ui/__init__.py，
    # submodule_search_locations = ui 目录，相对导入可用）。

    registry.register_welcome_tab(
        plugin_name="project-dashboard",
        mode_key="project-dashboard",
        label="📊 项目看板",
        render_func=_render_welcome_tab,
        priority=0,
    )
    logger.info("[project-dashboard] UI components registered")
