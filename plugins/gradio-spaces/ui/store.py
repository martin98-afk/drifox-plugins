"""收藏与命名接口摘要。持久化不包含表单值、用户文件和结果。"""

import json
from PyQt5.QtCore import QIODevice, QSaveFile


def save(path, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    file = QSaveFile(str(path))
    data = json.dumps(values, ensure_ascii=False).encode()
    if not file.open(QIODevice.WriteOnly) or file.write(data) != len(data) or not file.commit():
        raise OSError("写入应用数据失败。")


def cache(folder, favorites, key, methods):
    path = folder / "interfaces.json"
    try:
        known = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        known = {}
    if not isinstance(known, dict):
        known = {}
    entries = {app: known[app] for app in favorites if app in known}
    if methods and key in favorites:
        entries[key] = {
            name[:128]: [
                {
                    "name": str(p.get("parameter_name", ""))[:80],
                    "component": str(p.get("component", ""))[:60],
                    "optional": bool(p.get("parameter_has_default")),
                }
                for p in spec["parameters"][:100]
                if isinstance(p, dict)
            ]
            for name, spec in list(methods.items())[:50]
        }
    save(path, entries)
