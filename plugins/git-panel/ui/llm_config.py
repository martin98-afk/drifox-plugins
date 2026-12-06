# -*- coding: utf-8 -*-
"""git-panel LLM 配置辅助 — 提交描述生成的模型解析与调用材料

复用主程序模型配置（与 prompt-enhancer 同约定），全部走宿主内存态：
- 服务商/模型两级下拉：provider.list / model.enumerate 能力（内存态，
  用户刚加的服务商立即可见）；能力不可用（旧宿主 / 无活跃窗口）下拉为空，
  已存配置由设置卡回显逻辑保留不丢。
- 明文 API_KEY 经能力池 model.config_for / model.config 获取（内存态已解锁
  明文）；绝不 json.load(app.config)——密钥模式下磁盘 API_KEY 是密文/空串，
  不可用于请求。
- PluginConfigStore 读取 commit_prompt / commit_provider / commit_model 配置
  （服务商、模型分开存，对齐 vision-proxy）；commit_model 存旧格式
  「服务商:模型名」合并值时按兼容路径拆分。
- get_llm_config：override 优先，回退调用方当前会话模型
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

PLUGIN_NAME = "git-panel"

DEFAULT_COMMIT_PROMPT = (
    "你是一名资深软件工程师。请根据暂存区的代码变更生成一条简洁专业的 Git 提交描述："
    "使用中文；第一行概括本次变更的目的与要点（格式可参考 feat/fix/docs/chore: 范围 - 摘要）；"
    "如有关键改动点可用短句补充；不要用 Markdown 代码块包裹、不要解释，只输出提交描述本身。\n"
    "输入包含变更文件清单（含状态与增删行数）与逐文件 diff；"
    "标注「diff 已截断」或「diff 未包含」的文件只有清单信息，"
    "请依据文件名、状态与行数合理概括其改动，不要假装读过未提供的 diff。\n"
    "描述范围严格限定在所提供的文件清单与 diff 之内：工作区中未暂存的改动、"
    "未跟踪文件、清单外的内容都未提供给你，禁止描述或提及。\n"
    "「最近提交」部分仅用于学习本仓库的书写风格，不要照抄其中的内容。"
)

def _caps(name: str) -> Any:
    """取宿主能力（设置卡无 ctx，走 caps_for 按插件名解析到活跃窗口）。"""
    try:
        from app.plugins.sdk import caps_for

        return caps_for(name, plugin=PLUGIN_NAME, surface="ui")
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[git-panel] 取能力 {name} 失败: {e}")
        return None


def load_provider_entries() -> List[Dict[str, Any]]:
    """内存态服务商清单（provider.list 能力）；不可用返回 []（下拉留空保已存值）。"""
    fn = _caps("provider.list")
    if not callable(fn):
        return []
    try:
        items = fn() or []
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[git-panel] provider.list 调用失败: {e}")
        return []
    return [p for p in items if isinstance(p, dict)]


def load_models_of(provider_id: str) -> List[Tuple[str, bool]]:
    """指定服务商的模型列表 [(name, is_current)]（model.enumerate 能力）；不可用返回 []。"""
    if not provider_id:
        return []
    fn = _caps("model.enumerate")
    if not callable(fn):
        return []
    try:
        items = fn(provider_id) or []
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[git-panel] model.enumerate 调用失败: {e}")
        return []
    return [
        (str(m.get("name")), bool(m.get("is_current")))
        for m in items if isinstance(m, dict) and m.get("name")
    ]


def load_provider_tree() -> List[Tuple[str, str]]:
    """服务商两级下拉的第一级选项：[(display, config_id)]。

    走 provider.list（内存态，用户刚加的服务商立即可见）；能力不可用
    （旧宿主 / 无活跃窗口）返回 []，由设置卡回显逻辑保住已存值。
    """
    out: List[Tuple[str, str]] = []
    for p in load_provider_entries():
        pid = str(p.get("id") or "")
        if not pid:
            continue
        label = str(p.get("display_name") or pid)
        if p.get("is_current"):
            label = f"{label}（当前）"
        out.append((label, pid))
    return out


def load_models_by_tree(provider_id: str) -> List[Tuple[str, bool]]:
    """服务商两级下拉的第二级选项：[(模型名, 是否当前)]（model.enumerate 能力）。

    能力不可用返回 []，由设置卡回显逻辑保住已存值。
    """
    return load_models_of(provider_id)


def _pool_resolve_config(provider: str = "", model: str = "") -> Optional[Dict[str, Any]]:
    """能力池解析完整模型配置（含明文 key）；不可用返回 None。

    model.config_for 按名五级解析（「服务商:模型 / 服务商 / 模型名」，
    capability_type 缺省 chat）；provider/model 均空时走 model.config
    无参调用沿用当前会话模型。旧 model.config 带参是 config_id 匹配、
    空 config_id 忽略 model，语义不符，不走。
    """
    try:
        from app.plugins.sdk import pool_for

        pool = pool_for(plugin=PLUGIN_NAME, surface="ui")
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[git-panel] 取能力池失败: {e}")
        return None
    if pool is None:
        return None
    try:
        if provider or model:
            resolve = pool["model.config_for"]
            if not callable(resolve):
                return None
            query = f"{provider}:{model}" if provider and model else (provider or model)
            cfg = resolve(query)
        else:
            resolve = pool["model.config"]
            if not callable(resolve):
                return None
            cfg = resolve()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[git-panel] 模型配置解析失败: {e}")
        return None
    # 「配置非空」判据：免鉴权服务商 API_KEY 本就为空；服务返回空
    # （服务商不存在 / 宿主未就绪）→ None，指名的服务商失效不串别的服务商
    return cfg if isinstance(cfg, dict) and cfg else None


def get_llm_config(
    override_provider: str = None,
    override_model: str = None,
) -> Optional[Dict[str, Any]]:
    """取本次生成用的模型配置；override 优先，回退调用方当前会话模型；无 → None。

    取配置的唯一正确通道是宿主内存态：能力池 model.config_for（按名五级
    解析）/ model.config（无参 = 当前会话模型）。
    **绝不 json.load(app.config)**：密钥模式下磁盘 API_KEY 是密文或空串，
    拿它发请求必然 401。
    """
    cfg = _pool_resolve_config(override_provider or "", override_model or "")
    # 判据是「配置非空」：免鉴权服务商 API_KEY 本为空，
    # build_openai_client 会剥掉 Authorization 头；
    # 服务返回空（服务商不存在 / 宿主未就绪）→ None，
    # 显式指名的服务商失效时不静默串到别的服务商
    return cfg


def resolve_model(provider_raw: str, model_raw: str) -> Optional[Tuple[str, str]]:
    """commit_provider + commit_model 配置 → (provider, model)；两键均空 → None。

    两键均空 = None = 沿用调用方当前会话模型（get_llm_config 传空
    provider/model 即取当前会话配置，与旧的内存兜底语义一致）。新格式两键
    分开存（对齐 vision-proxy）；commit_model 存旧格式「服务商:模型名」合并值
    时直接拆分。只配 provider 不配 model = 用该服务商的默认模型。
    """
    provider = str(provider_raw or "").strip()
    model = str(model_raw or "").strip()
    if not provider and ":" in model:
        # 旧格式兼容：「Provider:Model」合并值
        provider, model = model.split(":", 1)
        provider, model = provider.strip(), model.strip()
    if not provider:
        # 跟随态：完全沿用当前会话模型，忽略可能残留的 model 键
        return None
    return provider, model


def strip_thinking(text: str) -> str:
    """移除模型输出中的 <think>…</think> 思考内容"""
    if not text:
        return text
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    return text.strip()


def load_plugin_text_config(key: str, default: str) -> str:
    """读插件文本配置，空值回默认"""
    try:
        from app.plugins.managers.plugin_config_store import PluginConfigStore

        val = PluginConfigStore().get(PLUGIN_NAME, key)
    except Exception as e:
        logger.debug(f"[git-panel] 读配置 {key} 失败: {e}")
        val = None
    text = str(val).strip() if val else ""
    return text or default
