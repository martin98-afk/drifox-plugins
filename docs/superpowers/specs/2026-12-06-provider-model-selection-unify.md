# 服务商/模型选择统一方案

## 背景

prompt-enhancer、git-panel 等插件都用「服务商 + 模型」两级下拉，但形态不统一：模型下拉首项是「当前模型 / 跟随当前会话模型」空值占位，服务商下拉有的有「跟随当前会话」有的没有。一级可编辑下拉插件（cron-tasks / bili-scroll / meeting-notes / voice-input / voice-reply）则把「跟随」和手填混在一起。

宿主能力池（`D:/work/DriFox/app/plugins/capabilities/providers/model_meta.py`）已提供足够信息：
- `provider.list`：`id / provider_name / display_name / is_current / model_count / models_dev_id / capability_type`
- `model.enumerate`：`name / is_current / supports_vision / supports_thinking / context_limit / note / capability_type`
- `capability_type` 是服务商实例级字段（缺省 `chat`），可区分 chat / image / video / speech
- `supports_vision` 来自 `resolve_capabilities_for_model`，用户声明优先于 models.dev 推断

## 目标语义（统一口径）

1. **「跟随」只在服务商层表达**：服务商下拉第一项为「跟随当前会话」（`userData=""`）。
2. **模型层永不含空值占位**：模型下拉只列具体模型；`is_current` 的模型标注「（当前）」。
3. **服务商=跟随当前会话时，模型下拉禁用（置灰）**：完全沿用当前会话的模型；模型配置键清空。
4. **未配置/首次安装**：两键皆空时运行时仍兜底 `model.config()`（跟随当前会话模型），避免开箱报错。UI 上「跟随」由服务商层的空值表达。
5. **能力过滤按实例类型**：chat 类插件只列 `capability_type=chat` 的服务商；语音插件只列 `speech`；视觉插件只列 `supports_vision=True` 的模型（且服务商仍受其 capability_type 限制）；生图类只列 `image`。`supports_thinking / context_limit / note` 只做展示标注，不过滤。

## 改造范围

### 两级下拉插件（去占位 + 补跟随项 + 模型置灰联动）
- `prompt-enhancer/ui/__init__.py`
- `git-panel/ui/config_card.py` + `ui/llm_config.py`
- `vision-proxy/ui/config_card.py`（视觉过滤）
- `chinese-chess/ui/config_card.py`（红黑双方各一组）

### 一级可编辑下拉插件（改两级 + 去跟随占位 + 能力过滤）
- `cron-tasks/ui/cards.py` + `crontasks_core/scheduler.py`（`config_id||model` 复合键保持不变，UI 改两级）
- `bili-scroll/ui/settings_card.py` + `biliscroll_core/round_runner.py`
- `meeting-notes/ui/config_card.py` + `ui/config.py` + `ui/summary.py`（summary 有 ASR capability_type 过滤）
- `voice-input/ui/config_card.py` + `ui/host_source.py`（speech 过滤）
- `voice-reply/ui/config_card.py` + `ui/host_source.py`（speech 过滤）
- `group-channel/ui/`（runtime 里已有 provider.list / model.enumerate，据此改两级）

### 宿主（本轮不改）
- 宿主 E1 卡 `type=model` 的渲染器（`app/widgets/cards/settings/plugin_config_form.py`）保持不变：内置插件 system-question / system-subagent / system-title-generator 依赖其空值首项表达「跟随当前会话」，改了会破坏回显。
- 本轮只改 drifox-plugins2 里插件自绘的设置卡；无需新增宿主能力，`provider.list` / `model.enumerate` 字段已足够。

## 兼容性

- 历史 `Provider:Model` 合并值、`config_id||model` 复合键、`__default__` 哨兵值均保留拆分兼容。
- 旧插件配置里模型键为空、服务商键为空：回显时服务商落到「跟随当前会话」，模型下拉置灰，运行时兜底当前会话模型。
- 模型/服务商被删除时：回显把已存值插到首位保住，不静默丢配置。
- qfluentwidgets 不可用时保持现有降级（下拉为空/原生控件）。

## 验证

- 各插件加载设置卡不报错；回显已存值不丢。
- 服务商切「跟随当前会话」→ 模型下拉置灰、模型键清空；切具体服务商 → 模型列该服务商具体模型。
- 视觉插件只列支持视觉的模型；语音插件只列 speech 实例。
- 宿主 E1 自动卡 `model` 类型下拉无空值首项（除非显式 placeholder）。
- 跑宿主相关单测：`tests/plugins/test_capability_provider_list.py`、`test_capability_config_and_model.py`。
