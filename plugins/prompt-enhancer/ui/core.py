# -*- coding: utf-8 -*-
"""提示词优化工坊 — 内置角度合并、分类与自定义角度持久化（纯 Python，不引 Qt）。

存储位置：通过 plugin.config.write 写入自管键 ``workshop_state``
（config.json 顶层字典，不参与自动表单渲染）。

状态结构：
    {
      "revision": 1,
      "legacy_migrated": bool,
      "angle_overrides": {"<builtin_id>": {"name":..., "prompt":..., "tagline":..., "category":..., "enabled":..., "default_selected":...}},
      "custom_angles": [ {angle dict with builtin=False} ],
      "custom_categories": [ {"id", "name", "color", "builtin": False} ],
      "category_order": [id, ...],
      "last_selected": [angle_id, ...],
      "max_selection": 3,
      "global_rules_enabled": True,
      "global_rules_override": "",
      "exec_mode": "merge" | "serial" | "parallel"
    }

角度一律以 ``angle["id"]`` 标识；内置修改只写 override，不改打包文件，
因此升级包新增的内置角度会自动出现，「恢复默认」也能精确回到内置原稿不丢自定义。
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
from typing import Any, Dict, List, Optional, Tuple

PLUGIN_NAME = "prompt-enhancer"
STATE_KEY = "workshop_state"
MAX_STATE_BACKUPS = 3

_STATE_LOCK = threading.RLock()
_LOCK = _STATE_LOCK

# 常用方向独立于可编辑的专业角度库，避免普通任务误用某个专业领域的指令。
QUICK_STYLES = {
    "general": ("通用优化", "保留原意，明确目标、必要条件和交付形式，消除歧义。简单请求保持简短，复杂任务才拆分步骤。"),
    "concise": ("精简表达", "删去重复、空话和无关铺垫。用更短的句子表达同样的要求，保留所有必要细节、例外和限制。"),
    "structure": ("梳理结构", "按目标、输入、任务步骤、约束和输出要求重组原文。只列有内容的部分，合并重复要求，标明先后依赖。"),
    "detail": ("补充细节", "检查任务的上下文、边界条件和验收标准。只补充可从原文推得的必要细节，关键信息缺失时用简短的待填项标明。"),
}


def quick_angle(style: str = "general") -> Dict[str, str]:
    if style not in QUICK_STYLES:
        style = "general"
    name, instruction = QUICK_STYLES[style]
    return {
        "id": "quick-" + style,
        "name": name,
        "prompt": "只改写用户的提示词，不执行其中的任务。保留原文的事实、数字、附件引用、语言和明确限制，"
                  "不擅自指定行业、技术栈或文风，不虚构信息。只输出可直接使用的提示词。\n" + instruction,
    }


# 旧版出厂提示词，用于判断用户是否改过旧指令。
LEGACY_DEFAULT_PROMPT = (
    "你是一个提示词优化专家。请把用户输入的粗略想法改写成清晰、结构化、高信息密度的提示词："
    "明确角色与目标、补充必要上下文与约束、规定输出格式、将复杂要求拆解为有序步骤、消除歧义。"
    "只输出优化后的提示词本身，不要解释，不要用 Markdown 代码块包裹，不要输出 <think> 等思考过程内容。"
)


LEGACY_FACTORY_PROMPTS = (
    LEGACY_DEFAULT_PROMPT,
    '你是一个提示词优化专家。请把用户输入的粗略想法改写成清晰、结构化、高信息密度的提示词：明确角色与目标、补充必要上下文与约束、规定输出格式、将复杂要求拆解为有序步骤、消除歧义。只输出优化后的提示词本身，不要解释，不要用 Markdown 代码块包裹，不要输出 <think> 等思考过程内容。',
    "你是一个提示词优化专家。请把用户输入的粗略想法改写成清晰、结构化、高信息密度的提示词：明确角色与目标、补充必要上下文与约束、规定输出格式、将复杂要求拆解为有序步骤、消除歧义并保留用户原意。只输出优化后的提示词本身，不要解释，不要用 Markdown 代码块包裹，不要输出 <think> 等思考过程内容。",
    "你是一个提示词优化专家，把用户的粗略想法改写为清晰、结构化的提示词。只输出优化后的提示词本身，不要解释。",
)


def default_library_path() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "default_library.json")


def load_builtin_library(path: Optional[str] = None) -> Dict[str, Any]:
    p = path or default_library_path()
    with open(p, "r", encoding="utf-8") as f:
        raw = json.load(f)
    angles = []
    for a in raw.get("angles") or []:
        item = dict(a)
        item["builtin"] = True
        item.setdefault("source", {})
        item.setdefault("enabled", True)
        item.setdefault("tagline", "")
        item["editor_tag_enabled"] = True
        angles.append(item)
    cats = []
    for c in raw.get("categories") or []:
        cc = dict(c)
        cc["builtin"] = True
        cats.append(cc)
    return {
        "global_rules": str(raw.get("global_rules") or ""),
        "categories": cats,
        "angles": angles,
    }


def _clean_str(v: Any) -> str:
    return "" if v is None else str(v)


def _slugify(text: str, fallback: str = "angle") -> str:
    base = re.sub(r"[^A-Za-z0-9_\-]+", "-", _clean_str(text)).strip("-")
    return base or fallback


def default_categories() -> List[Dict[str, Any]]:
    return load_builtin_library()["categories"]


class AngleLibrary:
    """角度库读写器：线程安全，通过配置能力持久化，另留一份备份文件防外部清配置误伤。"""

    SETTING_STORE = None

    def __init__(self, store: Any, backup_dir: Optional[str] = None, builtin_path: Optional[str] = None):
        self.store = store
        self.backup_dir = backup_dir
        self._builtin = load_builtin_library(builtin_path)
        self._builtin_angle_map = {a["id"]: a for a in self._builtin["angles"]}
        self._builtin_cat_map = {c["id"]: c for c in self._builtin["categories"]}
        self._migrate_legacy()

    def _get_state(self) -> Dict[str, Any]:
        with _LOCK:
            st = self.store.get(PLUGIN_NAME, STATE_KEY) or {}
            if not isinstance(st, dict):
                st = {}
            state = {
                "revision": int(st.get("revision") or 1),
                "legacy_migrated": bool(st.get("legacy_migrated", False)),
                "angle_overrides": copy.deepcopy(st.get("angle_overrides")) if isinstance(st.get("angle_overrides"), dict) else {},
                "custom_angles": [dict(a) for a in (st.get("custom_angles") or []) if isinstance(a, dict) and a.get("id") and a.get("name")],
                "custom_categories": [dict(c) for c in (st.get("custom_categories") or []) if isinstance(c, dict) and c.get("id")],
                "category_order": [str(c) for c in (st.get("category_order") or []) if c],
                "selection_saved": bool(st.get("selection_saved", st.get("last_selected"))),
                "quick_style": st.get("quick_style") if st.get("quick_style") in QUICK_STYLES else "general",
                "last_selected": [str(i) for i in (st.get("last_selected") or []) if i],
                "max_selection": max(1, min(12, int(st.get("max_selection") or 3))),
                "global_rules_enabled": bool(st.get("global_rules_enabled", True)),
                "global_rules_override": _clean_str(st.get("global_rules_override")),
                "exec_mode": str(st.get("exec_mode") or "merge") if st.get("exec_mode") in ("merge", "serial", "parallel") else "merge",
                "output_tokens": max(2048, min(131072, int(st.get("output_tokens") or 16384))),
            }
            return state

    def _save_state(self, state: Dict[str, Any]) -> bool:
        payload = dict(state)
        payload["revision"] = int(payload.get("revision") or 1) + 1
        with _LOCK:
            ok = bool(self.store.set_values(PLUGIN_NAME, {STATE_KEY: payload}))
            if ok:
                self._write_backup(payload)
            return ok

    def _write_backup(self, payload: Dict[str, Any]) -> None:
        if not self.backup_dir:
            return
        try:
            os.makedirs(self.backup_dir, exist_ok=True)
            path = os.path.join(self.backup_dir, "workshop_state_backup.json")
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            # 从最早一份倒序轮换，避免三份备份全都变成刚写入的内容。
            for idx in range(MAX_STATE_BACKUPS - 1, 0, -1):
                src = path if idx == 1 else f"{path}.{idx - 1}"
                if os.path.exists(src):
                    os.replace(src, f"{path}.{idx}")
            os.replace(tmp, path)
        except OSError:
            pass

    def _migrate_legacy(self) -> None:
        """旧版用户若手改过 ``enhance_prompt``，自动迁移成自定义角度第一项（只跑一次不重复）。"""
        st = self._get_state()
        if st.get("legacy_migrated"):
            return
        try:
            legacy = _clean_str(self.store.get(PLUGIN_NAME, "enhance_prompt", "")).strip()
        except Exception:
            legacy = ""
        norm_legacy = legacy
        is_builtin_style = (not norm_legacy) or any(norm_legacy == s.strip() for s in LEGACY_FACTORY_PROMPTS)
        if legacy and not is_builtin_style:
            custom = self._new_angle_obj(
                name="我的经典增强（旧迁移）",
                tagline="从旧版增强指令自动迁移过来的专属方向",
                category="custom",
                prompt=legacy,
            )
            st["custom_angles"] = [custom] + [a for a in st["custom_angles"] if a["id"] != custom["id"]]
            # 用 title 作为 custom id 哈希防冲突
        st["legacy_migrated"] = True
        self._save_state(st)

    # ── 读取合并视图 ──
    def categories(self) -> List[Dict[str, Any]]:
        st = self._get_state()
        cats: List[Dict[str, Any]] = []
        seen = set()
        for c in self._builtin["categories"]:
            cats.append(dict(c))
            seen.add(c["id"])
        for c in st["custom_categories"]:
            if c["id"] in seen:
                # 允许覆盖内置标签名/颜色
                for idx, item in enumerate(cats):
                    if item["id"] == c["id"]:
                        merged = dict(item)
                        merged["name"] = _clean_str(c.get("name")) or item["name"]
                        merged["color"] = _clean_str(c.get("color")) or item.get("color", "#888888")
                        cats[idx] = merged
                        break
                continue
            nc = dict(c)
            nc["builtin"] = False
            cats.append(nc)
            seen.add(c["id"])
        order = st["category_order"]
        if order:
            rank = {cid: i for i, cid in enumerate(order)}
            cats.sort(key=lambda x: rank.get(x["id"], len(rank) + 100))
        return cats

    def all_angles(self, include_disabled: bool = True) -> List[Dict[str, Any]]:
        st = self._get_state()
        out: List[Dict[str, Any]] = []
        cat_name = {c["id"]: c["name"] for c in self.categories()}
        for a in self._builtin["angles"]:
            merged = dict(a)
            merged["source"] = dict(a.get("source") or {})
            ov = st["angle_overrides"].get(a["id"]) or {}
            for k, v in ov.items():
                if v is not None:
                    merged[k] = v
            merged["builtin"] = True
            merged["default_selected"] = bool(merged.get("default_selected", False))
            merged["category_name"] = cat_name.get(merged["category"], merged["category"])
            if include_disabled or merged.get("enabled", True):
                out.append(merged)
        for a in st["custom_angles"]:
            if a["id"] in self._builtin_angle_map:
                continue
            m = dict(a)
            m["builtin"] = False
            m["enabled"] = bool(m.get("enabled", True))
            m.setdefault("tagline", "")
            m.setdefault("source", {"title": "自定义角度", "url": ""})
            m["category_name"] = cat_name.get(m.get("category", "custom"), "自定义")
            if include_disabled or m.get("enabled", True):
                out.append(m)
        return out

    def enabled_angles(self) -> List[Dict[str, Any]]:
        return self.all_angles(include_disabled=False)

    def get_angle(self, angle_id: str) -> Optional[Dict[str, Any]]:
        for a in self.all_angles():
            if a["id"] == angle_id:
                return a
        return None

    def last_selected_ids(self) -> List[str]:
        st = self._get_state()
        enabled = self.enabled_angles()
        valid = {a["id"] for a in enabled}
        ids = st["last_selected"] if st["selection_saved"] else default_selected_ids(enabled)
        return [i for i in dict.fromkeys(ids) if i in valid][:st["max_selection"]]

    def save_last_selected(self, ids: List[str], style: Optional[str] = None) -> bool:
        st = self._get_state()
        st["last_selected"] = list(dict.fromkeys(str(i) for i in ids))[:st["max_selection"]]
        st["selection_saved"] = True
        if style in QUICK_STYLES:
            st["quick_style"] = style
        return self._save_state(st)

    def resolve_angles(self, ids: List[str], style: str) -> List[Dict[str, Any]]:
        if not ids:
            return [quick_angle(style)]
        enabled = {a["id"]: a for a in self.enabled_angles()}
        keys = list(dict.fromkeys(ids))
        if len(keys) > self.prefs()["max_selection"]:
            raise ValueError("已超过可选上限，请减少角度或在设置中调整上限")
        if any(i not in enabled for i in keys):
            raise ValueError("所选角度已隐藏或删除，请重新选择")
        return [enabled[i] for i in keys]

    def prefs(self) -> Dict[str, Any]:
        st = self._get_state()
        return {
            "quick_style": st["quick_style"],
            "max_selection": st["max_selection"],
            "global_rules_enabled": st["global_rules_enabled"],
            "global_rules_override": st["global_rules_override"],
            "global_rules_default": self._builtin["global_rules"],
            "exec_mode": st["exec_mode"],
            "output_tokens": st["output_tokens"],
        }

    # ── 写入操作 ──
    def update_angle(self, angle_id: str, patch: Dict[str, Any]) -> bool:
        allowed = ("name", "tagline", "category", "prompt", "enabled", "default_selected", "source")
        picked = {k: v for k, v in patch.items() if k in allowed}
        if not picked:
            return False
        st = self._get_state()
        if angle_id in self._builtin_angle_map:
            ov = dict(st["angle_overrides"].get(angle_id) or {})
            ov.update(picked)
            st["angle_overrides"][angle_id] = ov
        else:
            found = False
            for i, a in enumerate(st["custom_angles"]):
                if a["id"] == angle_id:
                    st["custom_angles"][i] = {**a, **picked}
                    found = True
                    break
            if not found:
                return False
        return self._save_state(st)

    def create_angle(self, name: str, prompt: str, category: str = "custom", tagline: str = "", source: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        st = self._get_state()
        existing = {a["id"] for a in st["custom_angles"]} | set(self._builtin_angle_map.keys())
        import time

        base = _slugify("custom")
        cid = base + "-" + str(int(time.time() * 1000))[-6:]
        while cid in existing:
            cid += "x"
        a = self._new_angle_obj(name=name, prompt=prompt, category=category, tagline=tagline, source=source, angle_id=cid)
        st["custom_angles"].append(a)
        if not self._save_state(st):
            raise OSError("新建角度失败，请检查配置目录是否可写")
        return a

    def delete_angle(self, angle_id: str) -> bool:
        if angle_id in self._builtin_angle_map:
            # 内置不物理删除，设为隐藏
            return self.update_angle(angle_id, {"enabled": False})
        st = self._get_state()
        before = len(st["custom_angles"])
        st["custom_angles"] = [a for a in st["custom_angles"] if a["id"] != angle_id]
        return len(st["custom_angles"]) != before and self._save_state(st)

    def copy_angle(self, angle_id: str) -> Optional[Dict[str, Any]]:
        src = self.get_angle(angle_id)
        if not src:
            return None
        return self.create_angle(
            name=f"{src['name']}（副本）",
            prompt=src["prompt"],
            category=src.get("category") or "custom",
            tagline=src.get("tagline", ""),
            source=src.get("source"),
        )

    def reset_angle(self, angle_id: str) -> bool:
        stamp = self._get_state()
        if angle_id in self._builtin_angle_map:
            stamp["angle_overrides"].pop(angle_id, None)
            return self._save_state(stamp)
        return True

    def create_category(self, name: str, color: str = "#d6c3ff", category_id: Optional[str] = None) -> Dict[str, Any]:
        st = self._get_state()
        cid = category_id or _slugify("cat")
        used = {c["id"] for c in self.categories()}
        base = cid
        n = 2
        while cid in used and cid != category_id:
            cid = f"{base}-{n}"
            n += 1
        obj = {"id": cid, "name": _clean_str(name).strip() or "新分类", "color": color, "builtin": False, "custom": True, "description": ""}
        st["custom_categories"] = [c for c in st["custom_categories"] if c["id"] != cid] + [obj]
        if not self._save_state(st):
            raise OSError("新建分类失败，请检查配置目录是否可写")
        return obj

    def update_category(self, category_id: str, name: str, color: Optional[str] = None) -> bool:
        st = self._get_state()
        for c in st["custom_categories"]:
            if c["id"] == category_id:
                c["name"] = name.strip() or c["name"]
                if color:
                    c["color"] = color
                return self._save_state(st)
        # 内置分类白名单覆盖名称：暂考虑复用 custom_categories 兼并分支
        bc = self._builtin_cat_map.get(category_id)
        if bc:
            new_item = {"id": category_id, "name": name.strip() or bc["name"], "color": color or bc.get("color", "#888888")}
            st["custom_categories"] = [c for c in st["custom_categories"] if c["id"] != category_id] + [new_item]
            return self._save_state(st)
        return False

    def delete_category(self, category_id: str) -> bool:
        st = self._get_state()
        if category_id in self._builtin_cat_map or not any(c["id"] == category_id for c in st["custom_categories"]):
            return False
        st["custom_categories"] = [c for c in st["custom_categories"] if c["id"] != category_id]
        # 把落在此分类下的自定义角度移入 custom 分类
        for a in st["custom_angles"]:
            if a.get("category") == category_id:
                a["category"] = "custom"
        # 内置角度若改到了此分类，清 override 的 category 让它回原分类
        for k, ov in st["angle_overrides"].items():
            if ov.get("category") == category_id:
                ov.pop("category", None)
        return self._save_state(st)

    def update_prefs(self, **kw: Any) -> bool:
        st = self._get_state()
        if "max_selection" in kw:
            st["max_selection"] = max(1, min(12, int(kw["max_selection"])))
        if "global_rules_enabled" in kw:
            st["global_rules_enabled"] = bool(kw["global_rules_enabled"])
        if "global_rules_override" in kw:
            st["global_rules_override"] = _clean_str(kw["global_rules_override"])
        if "exec_mode" in kw and kw["exec_mode"] in ("merge", "serial", "parallel"):
            st["exec_mode"] = kw["exec_mode"]
        if "output_tokens" in kw:
            st["output_tokens"] = max(2048, min(131072, int(kw["output_tokens"])))
        return self._save_state(st)

    def get_global_rules(self) -> str:
        st = self._get_state()
        if not st["global_rules_enabled"]:
            return ""
        return st["global_rules_override"].strip() or self._builtin["global_rules"]

    def reset_all_builtin_defaults(self) -> bool:
        st = self._get_state()
        st["angle_overrides"] = {}
        st["global_rules_override"] = ""
        st["global_rules_enabled"] = True
        self._save_state(st)
        return True

    # ── 导入 / 导出 ──
    def export_bundle(self) -> Dict[str, Any]:
        st = self._get_state()
        all_c = {c["id"] for c in self._builtin["categories"]}
        return {
            "type": "drifox-prompt-workshop",
            "version": 1,
            "custom_angles": st["custom_angles"],
            "custom_categories": [c for c in st["custom_categories"] if c["id"] not in all_c],
            "angle_overrides": st["angle_overrides"],
        }

    def import_bundle(self, data: Dict[str, Any]) -> Tuple[bool, str]:
        if not isinstance(data, dict) or data.get("type") != "drifox-prompt-workshop":
            return False, "不是提示词优化工坊的备份文件（缺少 type='drifox-prompt-workshop'）"
        st = self._get_state()
        known_ids = {a["id"] for a in st["custom_angles"]} | set(self._builtin_angle_map.keys())
        for raw_c in data.get("custom_categories") or []:
            if not isinstance(raw_c, dict) or not raw_c.get("id"):
                continue
            cid = str(raw_c["id"])
            if cid not in self._builtin_cat_map:
                obj = {
                    "id": cid,
                    "name": _clean_str(raw_c.get("name")) or cid,
                    "color": _clean_str(raw_c.get("color")) or "#d6c3ff",
                    "builtin": False,
                    "description": "",
                }
                st["custom_categories"] = [c for c in st["custom_categories"] if c["id"] != cid] + [obj]
        raw_angles = data.get("custom_angles") or []
        new_customs = []
        # 防 ID 碰撞时自动分配新 ID；
        used_custom_ids = {a["id"] for a in st["custom_angles"]}
        for raw_a in raw_angles:
            if not isinstance(raw_a, dict) or not _clean_str(raw_a.get("prompt")).strip():
                continue
            aid = _clean_str(raw_a.get("id")).strip()
            if not aid or aid in self._builtin_angle_map or aid in used_custom_ids:
                aid = self._unique_custom_id(known_ids)
            known_ids.add(aid)
            used_custom_ids.add(aid)
            item = self._new_angle_obj(
                name=_clean_str(raw_a.get("name")).strip() or "导入角度",
                prompt=_clean_str(raw_a.get("prompt")).strip(),
                category=_clean_str(raw_a.get("category")) or "custom",
                tagline=_clean_str(raw_a.get("tagline")),
                source=raw_a.get("source") if isinstance(raw_a.get("source"), dict) else None,
                angle_id=aid,
            )
            item["enabled"] = bool(raw_a.get("enabled", True))
            item["default_selected"] = bool(raw_a.get("default_selected", False))
            new_customs.append(item)
        st["custom_angles"] = st["custom_angles"] + new_customs
        st["custom_categories"] = [
            c for c in st["custom_categories"]
            if c["id"] in {a.get("category") for a in st["custom_angles"]} or c["id"] in {x["id"] for x in self._builtin["categories"]} or not any(c["id"] == d.get("id") for d in (data.get("custom_categories") or []) if isinstance(d, dict))
        ]
        ov = data.get("angle_overrides")
        if isinstance(ov, dict):
            for aid, patch in ov.items():
                if aid in self._builtin_angle_map and isinstance(patch, dict):
                    clean = {k: v for k, v in patch.items() if k in ("name", "tagline", "category", "prompt", "enabled", "default_selected")}
                    cur = dict(st["angle_overrides"].get(aid) or {})
                    cur.update(clean)
                    st["angle_overrides"][aid] = cur
        ok = self._save_state(st)
        return (True, f"成功导入 {len(new_customs)} 个角度") if ok else (False, "写入配置失败")

    def _unique_custom_id(self, used: set) -> str:
        import uuid

        cid = "ua-" + uuid.uuid4().hex[:8]
        while cid in used:
            cid = "ua-" + uuid.uuid4().hex[:8]
        return cid

    def _new_angle_obj(self, name: str, prompt: str, category: str, tagline: str = "", source: Optional[Dict[str, Any]] = None, angle_id: Optional[str] = None) -> Dict[str, Any]:
        return {
            "id": angle_id or self._unique_custom_id(set()),
            "category": category or "custom",
            "name": _clean_str(name).strip(),
            "tagline": _clean_str(tagline).strip(),
            "enabled": True,
            "builtin": False,
            "default_selected": False,
            "source": source if isinstance(source, dict) else {"title": "自定义角度", "url": ""},
            "prompt": _clean_str(prompt).strip(),
        }


def default_selected_ids(angles: List[Dict[str, Any]]) -> List[str]:
    """只预选用户标明的角度。空列表表示使用常用方向。"""
    return [a["id"] for a in angles if a.get("enabled", True) and a.get("default_selected")]


def compose_system_prompt(
    selected_angles: List[Dict[str, Any]],
    global_rules: str = "",
    extra_requirement: str = "",
) -> str:
    """把按优先级顺序选出的 1~N 个角度合成一份清楚不打架的 system prompt。"""
    parts: List[str] = []
    rules = (global_rules or "").strip()
    if rules:
        parts.append("【最高优先级通用底线（高于下方所有角度）】\n" + rules)

    if len(selected_angles) == 1:
        parts.append(f"【本次指定优化角度：{selected_angles[0]['name']}】\n{selected_angles[0]['prompt'].strip()}")
    else:
        names = " → ".join(a["name"] for a in selected_angles)
        parts.append(
            "【多角度协同改写任务】\n"
            f"请在一次输出中同时贯彻以下 {len(selected_angles)} 个优化角度：{names}。\n"
            "当不同角度的写法或格式要求冲突时，优先满足排在前面的角度。"
            + ("与通用底线冲突时以通用底线为准。" if rules else "")
        )
        for idx, a in enumerate(selected_angles, start=1):
            parts.append(f"—— 角度 {idx}：{a['name']} ——\n{a['prompt'].strip()}")

    if extra_requirement.strip():
        parts.append("【本次用户追加补充要求（在不违背原意前提下优先满足）】\n" + extra_requirement.strip())
    return "\n\n".join(parts)
