"""只发现本机程序，不运行探测命令。真正执行时只启动选中的一个 ACP 助手。"""

import json
import os
import shutil
import sys
from pathlib import Path
from typing import NamedTuple


class Harness(NamedTuple):
    title: str
    command: str
    args: tuple[str, ...] = ()
    adapter: str = ""


# 顺序也是初次使用时的优先级。与官方 ACP Registry 的 stdio 入口保持一致。
HARNESS = {
    "codex": Harness("Codex", "codex", adapter="codex-acp"),
    "claude": Harness("Claude Code", "claude", adapter="claude-agent-acp"),
    "gemini": Harness("Gemini CLI", "gemini", ("--acp",)),
    "opencode": Harness("OpenCode", "opencode", ("acp",)),
    "copilot": Harness("GitHub Copilot CLI", "copilot", ("--acp",)),
    "qwen": Harness("Qwen Code", "qwen", ("--acp",)),
    "kimi": Harness("Kimi CLI", "kimi", ("acp",)),
    "cursor": Harness("Cursor CLI", "cursor-agent", ("acp",)),
    "kiro": Harness("Kiro CLI", "kiro-cli", ("acp",)),
    "goose": Harness("Goose", "goose", ("acp",)),
    "pi": Harness("Pi ACP", "pi-acp"),
    "cline": Harness("Cline", "cline", ("--acp",)),
    "kilo": Harness("Kilo CLI", "kilo", ("acp",)),
    "auggie": Harness("Augment Code", "auggie", ("--acp",)),
    "codebuddy": Harness("CodeBuddy Code", "codebuddy", ("--acp",)),
}


def search_dirs():
    # 从 Finder / 开始菜单打开桌面时 PATH 经常缺少用户安装的 CLI。
    dirs = [Path(p) for p in os.get_exec_path() if p and os.path.isabs(p)]
    home = Path.home()
    if sys.platform == "win32":
        dirs.extend((home / "AppData/Roaming/npm", home / "scoop/shims"))
    else:
        dirs.extend((Path("/opt/homebrew/bin"), Path("/usr/local/bin"), home / ".npm-global/bin"))
    dirs.extend(home / p for p in (".local/bin", ".opencode/bin", ".bun/bin", ".cargo/bin", ".volta/bin"))
    if sys.platform == "darwin":
        dirs.append(home / "Library/pnpm")
    cwd = Path.cwd().resolve()
    return tuple(dict.fromkeys(folder for folder in dirs if folder.resolve() != cwd))


def locate(name, dirs=None):
    """只从绝对路径或已知的 bin 目录选择可执行文件，忽略相对 PATH 和工作目录。"""
    value = Path(name).expanduser()
    if value.is_absolute():
        candidates = [value]
    elif value.name == name and name not in ("", ".", ".."):
        candidates = [folder / value for folder in (search_dirs() if dirs is None else dirs)]
        if sys.platform == "darwin" and name == "codex":
            # Finder 启动时缺少终端注入的路径。只找 codex，不把应用内部目录加入其他进程的 PATH。
            for apps in (Path("/Applications"), Path.home() / "Applications"):
                candidates.extend((
                    apps / "Codex.app/Contents/Resources/codex",
                    apps / "ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
                ))
    else:
        return None
    for candidate in candidates:
        hit = shutil.which(str(candidate))
        if not hit:
            continue
        path = Path(hit)
        # 某些 npm 安装仅留下输出错误并退出的占位脚本。
        if name == "claude":
            try:
                if path.stat().st_size < 4096:
                    with path.open("rb") as stream:
                        if b"claude native binary not installed" in stream.read(1024).lower():
                            continue
            except OSError:
                continue
        return str(path)
    return None


def parse_args(value):
    if isinstance(value, str):
        value = value.strip()
        if value.startswith("["):
            try:
                value = json.loads(value)
            except json.JSONDecodeError as exc:
                raise ValueError(f"启动参数 JSON 第 {exc.lineno} 行第 {exc.colno} 列有误，也可以每行填一个参数") from exc
        else:
            value = [line.strip() for line in value.splitlines() if line.strip()]
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(s, str) and "\0" not in s for s in value):
        raise ValueError("启动参数应当每行一项，或使用 JSON 字符串数组")
    return value


def discover(cached_codex=None):
    dirs = search_dirs()
    available = {}
    for key, spec in HARNESS.items():
        binary = locate(spec.command, dirs)
        if key == "codex" and not binary and cached_codex:
            binary = locate(str(cached_codex))
        if binary:
            available[key] = binary
        elif spec.adapter and (direct := locate(spec.adapter, dirs)):
            available[key] = direct
    return available


def choose(config, spec, available):
    """旧预设沿用 Codex 或用户已配置的适配器。指定名称后绝不改投另一家。"""
    custom = str(config.get("command") or "").strip()
    choice = str(spec.get("harness") or config.get("harness") or "auto").strip().lower()
    if spec.get("legacy_codex"):
        choice = "custom" if custom else "codex"
    if choice == "auto":
        if custom:
            return "custom"
        if str(config.get("codex_path") or "").strip():
            return "codex"
        if not available:
            raise ValueError("还没找到本地助手。请安装并登录任意一个受支持的 CLI，或在高级设置中指定 ACP 程序。")
        return next(iter(available))
    if choice != "custom" and choice not in HARNESS:
        raise ValueError("未知的本地助手，请在插件设置中重新选择")
    return choice


def select_for_task(config, spec, available, task):
    """仅新预设允许任务开头的显式助手名，不从历史、引用或正文猜测目的地。"""
    if not spec.get("named_task") or spec.get("harness") or spec.get("legacy_codex"):
        return choose(config, spec, available)
    first = str(task or "").split(maxsplit=1)
    if not first or not first[0].startswith("@"):
        return choose(config, spec, available)
    key = first[0][1:].lower()
    if key not in HARNESS:
        raise ValueError("没有这个本地助手。请使用设置中的助手名称，或直接交给本地助手自动选择。")
    pinned = str(config.get("harness") or "auto").strip().lower()
    if pinned != "auto" or config.get("command") or config.get("codex_path"):
        selected = choose(config, spec, available)
        if key != selected:
            raise ValueError(f"已固定使用{title(selected)}。如要切换到 {title(key)}，请先修改默认助手。")
    if key not in available and not (key == "codex" and config.get("codex_path")):
        raise ValueError(f"未找到 {title(key)}。请先安装并登录该助手。")
    return key


def title(key):
    return HARNESS[key].title if key in HARNESS else "自定义 ACP"


def login_tip(key):
    if key == "codex":
        return "请在终端运行 codex login 完成登录"
    if key in HARNESS:
        return f"请在终端打开 {HARNESS[key].command}，完成 {title(key)} 登录后重试"
    return "请先在所选 ACP 程序中完成认证"
