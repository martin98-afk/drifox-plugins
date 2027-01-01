"""只在建模请求中指明已安装的本地工具。无需扫描文件或联网。"""

import re

_FORMAT = re.compile(r"(?<![a-z])(?:blender(?:mcp)?|glb|gltf|stl|fbx)(?![a-z])|\.blend(?![a-z])", re.I)
_SHAPE = re.compile(r"3d|三维|立体模型|建模", re.I)
_ACTION = re.compile(
    r"建模|建个|建一|制作|创建|做|搭建|生成|画|雕刻|捏|渲染|预览|设计|导出|转成|转换|打印(?!机)|修改|调整|打开|编辑|模型|场景|吉祥物"
    r"|\b(?:build|make|model|create|design|edit|render|convert|export|preview|print|sculpt)\b",
    re.I,
)
_OTHER = re.compile(
    r"(?:不用|不要用|别用|无需|不使用|禁止使用)\s*blender(?![-_ ]?mcp)|without blender(?![-_ ]?mcp)|别建模|不要建模|不做建模"
    r"|(?:统计|数据|业务|风险|数学|概率|回归|金融|数据库|领域|时序|机器学习|大模型|算法|预测|仿真|因果)建模"
    r"|(?:插件|脚本)(?:开发|源码|文档|安装|下载|版本|打包|测试)|(?:开发|修复|调试|打磨|安装|更新|卸载)\s*blender\s*插件"
    r"|(?:使用|只用|请用|用|通过|using |with )\s*(?:three\.?js|webgl|css|html|unity|unreal|cad|maya|solidworks|sketchup|freecad|openscad)(?![a-z])"
    r"|(?:3d|三维)\s*(?:网页|网站|页面|电影|打印机推荐|游戏开发|游戏引擎|地图导航)",
    re.I,
)
_INFO = re.compile(
    r"(?:为什么|为何|如何配置|怎么安装|怎么配置|介绍一下|什么是|解释一下).{0,80}(?:blender|mcp)"
    r"|(?:blender|mcp).{0,48}(?:为什么|是什么|怎么配置|如何安装|使用说明|连接教程)"
    r"|\b(?:what is|how to (?:install|configure)|why (?:does|is))\b.{0,80}\b(?:blender|mcp)\b",
    re.I,
)
_MCP = re.compile(r"(?<![a-z])mcp(?![a-z])|blender[-_ ]?mcp", re.I)
_WINDOW = re.compile(
    r"实时(?:操作|编辑|查看|控制|连接)|当前(?:打开|窗口|场景|视口|选中)"
    r"|已(?:经)?打开(?:了|着)?(?:的)?\s*(?:blender|场景|工程)|打开(?:着)?的\s*blender|正在运行|视口|连上|接管"
    r"|blender\s*(?:的)?\s*(?:窗口|里(?:面)?|中)\s*(?:当前|已|正|选中|的选中|打开|正在操作)"
    r"|blender\s*(?:的)?窗口(?:里|中|内)|(?:查看|读取|修改|控制|操作|连接|检查|看看)\s*(?:我|这个)?\s*(?:的)?\s*blender\s*(?:的)?(?:窗口|当前场景|选中)"
    r"|\b(?:open (?:blender|window|scene|session)|already open|active scene|selected objects?|live|viewport|currently open)\b",
    re.I,
)
_NO_MCP = re.compile(
    r"(?:别|不|不要|无需|不用|禁止|请勿)(?:再|想)?(?:要|连接|使用|启动|走|用|通过)?\s*(?:blender\s*)?mcp"
    r"|without (?:using )?mcp|no mcp|do(?:n't| not) use mcp|只(?:在|用)后台",
    re.I,
)
_BACKGROUND = re.compile(
    r"(?:别|不|不要|无需|不用|禁止|请勿)(?:再|想)?(?:打开|连接|启动|碰|操作|修改|动)?\s*(?:已打开的)?(?:blender\s*)?(?:窗口|实时连接)"
    r"|只(?:在|用)后台",
    re.I,
)
_LIVE_GUIDE = (
    "本次指定 MCP 或操作打开的 Blender 窗口。未列出的工具先用 tool_search 的 tool_names 查定义，再用 tool_execute 调用。"
    "先用 mcp_manage(action=list, name=blender-live) 检查本地服务。"
    "若为按需未连接，用 mcp_manage(action=enable, name=blender-live) 临时连接，遵守启动审批。"
    "已连接直接复用。总开关、此服务已关闭或用户拒绝时停止，不用其他途径绕过。"
    "用 tool_search 查 mcp__blender-live__get_scene_info 的定义，再用 tool_execute 先读取实际场景。"
    "按需查对象，只在用户要求修改时执行代码并复查。本轮临时连接的服务用完以 mcp_manage(action=disable, name=blender-live) 释放。"
    "保留用户原有连接。连接成功但窗口无响应时用 blender_doctor(mode=live) 诊断，不改其他场景，不下载依赖，不走 Bash。"
)
_GUIDE = (
    "已安装 DriFox「Blender 建模」。本次制作或修改模型时，先用 skill 加载 blender:blender-modeling，"
    "用 tool_search 的 tool_names 查 blender_doctor 和所需工具，再用 tool_execute 调用。"
    "后台检查用 blender_doctor(mode=background)，不凭 PATH 或系统 Python 判断。"
    "按返回的尺寸和路径核对后交付，保留各版工程。不要用 Bash 探测、建模、删草稿、分析报告或解析 GLB。"
    "已有模型每次传 blender_build 的 source，查物体用 views=[]，贴合用 df.touch，查接触用 contacts。查文件用 read。"
    "脚本报错用 code_file 引用已审阅的 model.py，传 edits 局部修正，保留原稿。"
    "角色、曲线、复杂造型和改版用 blender_build，规则装配用 blender_assemble，截面放样用 blender_loft。"
    "缺少引擎只可调用 blender_prepare 显示提问卡，用户拒绝、卡片不可用或明确要求离线就停止安装。"
    "不要自行用命令行、pip、MCP 或其他方式下载或安装 Blender。"
)
_PLUGIN_TOOLS = frozenset(
    "blender_doctor blender_prepare blender_build blender_assemble blender_loft "
    "blender_setup blender_scene blender_run blender_view".split()
)


def _modeling(context):
    text = str(context.get("message") or "")[:16384]
    if not text:
        return False
    if text.lstrip().lower().startswith("/blender "):
        return True
    if _OTHER.search(text) or _INFO.search(text):
        return False
    return bool(
        (_FORMAT.search(text) or _SHAPE.search(text))
        and (_ACTION.search(text) or _MCP.search(text) or _WINDOW.search(text))
    )


def _plugin_notice(context):
    """旧宿主可能把首轮输入后的工具变更通知当作当前消息。只识别本插件的工具名。"""
    text = str(context.get("message") or "")[:16384].strip()
    if not text.startswith("<system-reminder>") or not text.endswith("</system-reminder>"):
        return False
    _, tag, change = text.partition("<plugin-changed-hook>")
    change, end, _ = change.partition("</plugin-changed-hook>")
    return bool(tag and end and _PLUGIN_TOOLS.intersection(re.findall(r"\bblender_[a-z_]+\b", change)))


def _guide(text):
    if _BACKGROUND.search(text):
        return _GUIDE
    window = _WINDOW.search(text)
    if _NO_MCP.search(text):
        if window:
            return (
                "用户指定不用 MCP 操作当前窗口。用 tool_search 查询 blender_scene、blender_view，"
                "用 tool_execute 先读取场景。仅在用户要求修改时用 blender_run 并复查。"
                "尊重权限和停用状态，不改后台场景，不下载程序。"
            )
        return _GUIDE
    return _LIVE_GUIDE if window or _MCP.search(text) else _GUIDE


def route(event, context):
    if (
        event != "PreUserMessage"
        or context.get("is_subagent_call")
        or context.get("current_role", "primary") != "primary"
    ):
        return ""
    if not _modeling(context):
        return ""
    text = str(context.get("message") or "")
    if "blender:blender-modeling" in text or _TERMINAL.search(text):
        return ""
    return _guide(text)


def lookup(event, context):
    """精确查找没有结果时，提醒先排查工具开关，不推断引擎安装状态。"""
    tool = context.get("tool_name_native") or context.get("tool_name")
    if (
        event != "PostToolUse"
        or tool != "tool_search"
        or context.get("is_subagent_call")
        or context.get("current_role", "primary") != "primary"
        or not context.get("result_success")
    ):
        return ""
    args = context.get("args") or context.get("tool_input")
    names = args.get("tool_names") if isinstance(args, dict) else None
    if not isinstance(names, list) or not any(
        isinstance(n, str) and n.strip() in _PLUGIN_TOOLS for n in names
    ):
        return ""
    result = context.get("result_content")
    if not isinstance(result, str) or not result.startswith("没有找到匹配的工具"):
        return ""
    if not (_modeling(context) or _plugin_notice(context)):
        return ""
    return (
        "当前会话没有查到请求的 Blender 插件工具，尚不能判断本机有没有 Blender。"
        "请停止安装和建模，提示用户到「能力管理 → 工具 → Blender 建模」检查工具组和单项开关，"
        "并核对本会话的工具权限。不要下载程序，不要改走 Bash 或 MCP，不要自行改开关。"
    )


_FETCH = re.compile(
    r"\b(?:curl|wget|iwr|invoke-webrequest|invoke-restmethod|start-bitstransfer|urlretrieve|urlopen|requests\.get)\b",
    re.I,
)
_ARCHIVE = re.compile(r"blender(?:[-/_.\d][^\s\"']*)?\.(?:dmg|zip|tar\.xz|msi|exe)\b", re.I)
_INSTALL = re.compile(
    r"\b(?:pip[\d.]*|uv\s+(?:tool|pip)|brew|winget|choco|scoop|snap|apt(?:-get)?|dnf|flatpak)\s+install\s+"
    r"[^;&|\n]{0,256}?(?<![\w-])(?:bpy|blender(?:foundation\.blender)?|mcp-for-blender|blender-mcp)(?![\w-])"
    r"|\b(?:uvx|uv\s+tool\s+run|pipx\s+run)\s+[^;&|\n]{0,256}?\b(?:mcp-for-blender|blender-mcp)\b",
    re.I,
)
_RUN = re.compile(
    r"(?:^|[\s/\\\"'])blender(?:\.exe)?['\"]?\s+(?:[^\n;&|]{0,512}\s)?(?:-b|--background|-P|--python(?:-expr)?)(?:\s|$)"
    r"|\bpython[\d.]*\s+(?:-[co]\s+|[^\n]{0,80}<<)[\s\S]*?\b(?:import\s+bpy|from\s+bpy\s+import)\b",
    re.I,
)
_SCRIPT = re.compile(
    r"\b(?:python[\d.]*|py|node|ruby|perl)\s+[\s\S]{0,16384}?"
    r"(?:(?<![\w-])(?:model\.py|report\.json)|\.(?:blend|glb|gltf))\b",
    re.I,
)
_OUTPUT_DIR = re.compile(r"(?:^|[\\/\s'\"])Blender(?:[\\/\s'\"]|$)", re.I)
_CD_OUTPUT = re.compile(
    r"(?:^|[\s;&|])(?:cd|set-location)\s+(?:[^;&|\n]{0,2048}[\\/]|['\"])?Blender[\\/]?['\"]?\s*(?:&&|;|\n)\s*$",
    re.I,
)
_DELETE_OUTPUT = re.compile(
    r"(?<![^\s;&|])(?:rm|remove-item)\s+[^;&|\n]{0,2048}-[a-z0-9_]{8}(?:[\s/\\'\";&|]|$)", re.I
)
_TERMINAL = re.compile(
    r"(?<!别)(?<!不)(?<!不要)(?<!使)(?:用|使用|通过|只用|直接|with|using|via)\s*(?:bash|终端|命令行|shell|cli)(?![a-z])",
    re.I,
)


def guard(event, context):
    """为建模对话拦住常见的重复安装命令，保留本机检查、查资料和其他工作流。"""
    tool = context.get("tool_name_native") or context.get("tool_name") or ""
    if event != "PreToolUse" or tool.lower() != "bash":
        return ""
    notice = _plugin_notice(context)
    if not notice and not _modeling(context):
        return ""
    args = context.get("args") or context.get("tool_input") or {}
    command = str(context.get("command") or (args.get("command") if isinstance(args, dict) else "") or "")
    installing = _INSTALL.search(command) or (_FETCH.search(command) and _ARCHIVE.search(command))
    if not installing:
        message = "" if notice else str(context.get("message") or "")
        if _TERMINAL.search(message):
            return ""
        for deletion in _DELETE_OUTPUT.finditer(command):
            if _OUTPUT_DIR.search(deletion.group()) or _CD_OUTPUT.search(command[: deletion.start()]):
                return {"decision": "block", "output": "请保留 Blender 各版工程和草稿，直接交付最终版本。"}
        # 只有变更通知时，普通项目的同名报告不属于本插件。
        if not _RUN.search(command) and not (
            (not notice or _OUTPUT_DIR.search(command)) and _SCRIPT.search(command)
        ):
            return ""
        return {
            "decision": "block",
            "output": "请用 read 查看 report.json 或 model.py。核对导出模型用 blender_build 的 source 和 views=[]。"
            + _guide(message),
        }
    return {
        "decision": "block",
        "output": "已停止命令行安装。请用 tool_search 查 blender_doctor，先检查后台引擎。"
        "缺少引擎时仅通过 blender_prepare 向用户询问，拒绝或无法确认就停止。",
    }
