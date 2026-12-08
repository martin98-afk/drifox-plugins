# -*- coding: utf-8 -*-
"""配对与设备凭证。

- 配对码：6 位数字，5 分钟有效，一次性，连续 5 次错误作废。
- 设备 token：优先存系统密钥库（``secret.write``），密钥库不可用时只存 sha256 摘要，
  明文永不落盘。
- 设备元数据：``<app_data>/plugin_data/mobile-remote/devices.json``。
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

PLUGIN_NAME = "mobile-remote"
PAIR_CODE_TTL = 300
PAIR_MAX_FAILS = 5
_DEVICES_FILE = "devices.json"


def _cap(cap_id: str) -> Any:
    try:
        from app.plugins.sdk import caps_for

        return caps_for(cap_id, plugin=PLUGIN_NAME, surface="ui")
    except Exception:  # noqa: BLE001
        return None


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AuthStore:
    """配对码与设备 token 的唯一入口，线程安全。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._code = ""
        self._code_at = 0.0
        self._fails = 0
        self._devices: List[Dict[str, Any]] = []
        self._loaded = False

    # ── 存储 ──

    def data_dir(self) -> Path:
        fn = _cap("storage.data_dir")
        try:
            root = fn() if fn else None
        except Exception:  # noqa: BLE001
            root = None
        if not root:
            from app.plugins.sdk import get_app_data_dir

            root = get_app_data_dir()
        path = Path(root) / "plugin_data" / PLUGIN_NAME
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            raw = (self.data_dir() / _DEVICES_FILE).read_text(encoding="utf-8")
            data = json.loads(raw)
        except Exception:  # noqa: BLE001
            data = {}
        rows = data.get("devices") if isinstance(data, dict) else None
        self._devices = [r for r in (rows or []) if isinstance(r, dict) and r.get("device_id")]

    def _save(self) -> None:
        try:
            path = self.data_dir() / _DEVICES_FILE
            path.write_text(
                json.dumps({"devices": self._devices}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:  # noqa: BLE001
            pass

    # ── 配对码 ──

    def pair_code(self, renew: bool = False) -> str:
        """当前有效配对码；过期、已用或 renew=True 时重新生成。"""
        with self._lock:
            expired = not self._code or (time.time() - self._code_at) > PAIR_CODE_TTL
            if renew or expired:
                self._code = f"{secrets.randbelow(1000000):06d}"
                self._code_at = time.time()
                self._fails = 0
            return self._code

    def current_invite(self):
        """读取配对码与剩余时长，刷新设置卡不会续期或生成新邀请。"""
        with self._lock:
            left = self.pair_code_left()
            return (self._code if left > 0 else ""), left

    def pair_code_left(self) -> int:
        with self._lock:
            if not self._code:
                return 0
            return max(0, int(PAIR_CODE_TTL - (time.time() - self._code_at)))

    # ── 配对 ──

    def pair(self, code: str, device_name: str = "") -> Optional[Dict[str, Any]]:
        """校验配对码并签发 token。成功返回 {token, device_id, name}。"""
        with self._lock:
            self._load()
            if not self._code or (time.time() - self._code_at) > PAIR_CODE_TTL:
                self._code = ""
                return None
            if str(code or "").strip() != self._code:
                self._fails += 1
                if self._fails >= PAIR_MAX_FAILS:
                    self._code = ""
                return None

            token = secrets.token_urlsafe(32)
            device_id = secrets.token_hex(8)
            name = str(device_name or "").strip()[:40] or "手机设备"
            record = {
                "device_id": device_id,
                "name": name,
                "created_at": int(time.time()),
                "last_seen": int(time.time()),
                "token_hash": _hash(token),
            }
            writer = _cap("secret.write")
            stored = False
            if writer:
                try:
                    stored = bool(writer(f"device:{device_id}", token))
                except Exception:  # noqa: BLE001
                    stored = False
            record["in_keychain"] = stored
            self._devices.append(record)
            self._save()
            self._code = ""  # 一次性
            return {"token": token, "device_id": device_id, "name": name}

    # ── 校验 ──

    def verify(self, token: str) -> Optional[Dict[str, Any]]:
        token = str(token or "").strip()
        if not token:
            return None
        with self._lock:
            self._load()
            digest = _hash(token)
            for record in self._devices:
                device_id = str(record.get("device_id") or "")
                if record.get("token_hash"):
                    if secrets.compare_digest(str(record["token_hash"]), digest):
                        return record
                    continue
                if record.get("in_keychain"):
                    reader = _cap("secret.read")
                    try:
                        stored = reader(f"device:{device_id}") if reader else ""
                    except Exception:  # noqa: BLE001
                        stored = ""
                    if stored and secrets.compare_digest(stored, token):
                        return record
        return None

    def is_valid(self, token: str) -> bool:
        """长连接复核本地摘要，避免每个事件都访问密钥库。"""
        with self._lock:
            digest = _hash(token)
            return any(secrets.compare_digest(str(r.get("token_hash", "")), digest) for r in self._devices)

    def invalidate_code(self):
        with self._lock:
            self._code = ""

    def touch(self, device_id: str) -> None:
        with self._lock:
            self._load()
            for record in self._devices:
                if str(record.get("device_id") or "") == device_id:
                    if time.time() - record.get("last_seen", 0) < 30:
                        return
                    record["last_seen"] = int(time.time())
                    self._save()
                    return

    # ── 设备管理 ──

    def devices(self) -> List[Dict[str, Any]]:
        with self._lock:
            self._load()
            return [
                {
                    "device_id": str(r.get("device_id") or ""),
                    "name": str(r.get("name") or ""),
                    "created_at": r.get("created_at") or 0,
                    "last_seen": r.get("last_seen") or 0,
                    "in_keychain": bool(r.get("in_keychain")),
                }
                for r in self._devices
            ]

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            self._load()
            before = len(self._devices)
            self._devices = [r for r in self._devices if str(r.get("device_id") or "") != device_id]
            if len(self._devices) == before:
                return False
            writer = _cap("secret.write")
            if writer:
                try:
                    writer(f"device:{device_id}", "")
                except Exception:  # noqa: BLE001
                    pass
            self._save()
            return True

    def revoke_all(self) -> int:
        with self._lock:
            self._load()
            ids = [str(r.get("device_id") or "") for r in self._devices]
            self._devices = []
            writer = _cap("secret.write")
            for device_id in ids:
                if writer and device_id:
                    try:
                        writer(f"device:{device_id}", "")
                    except Exception:  # noqa: BLE001
                        pass
            self._save()
            return len(ids)
