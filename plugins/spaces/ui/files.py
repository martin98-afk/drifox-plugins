"""文件选择由用户完成，网页只能传项目 ID，不能指定磁盘路径。"""

import base64
import csv
import importlib.util
import io
import re
from pathlib import Path
from PyQt5.QtCore import QBuffer, QByteArray, QIODevice, QSaveFile, Qt
from PyQt5.QtGui import QImageReader
from . import publish

_spec = importlib.util.spec_from_file_location(
    "spaces_library", Path(__file__).resolve().parents[1] / "library.py"
)
library = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(library)


def clean_name(name):
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return safe[:130] or "无标题"


def write(path, raw):
    f = QSaveFile(str(path))
    if not f.open(QIODevice.WriteOnly) or f.write(raw) != len(raw) or not f.commit():
        raise OSError("写入失败，请检查磁盘空间与文件权限。")


def image(raw, edge):
    buf = QBuffer()
    buf.setData(QByteArray(raw))
    buf.open(QIODevice.ReadOnly)
    reader = QImageReader(buf)
    reader.setAutoTransform(True)
    if bytes(reader.format()).lower() not in {b"jpeg", b"png", b"gif", b"webp", b"bmp"}:
        raise ValueError("无法预览这张图片。")
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > 80000000:
        raise ValueError("无法预览此尺寸。")
    if max(size.width(), size.height()) > edge:
        reader.setScaledSize(size.scaled(edge, edge, Qt.KeepAspectRatio))
    img = reader.read()
    out = QBuffer()
    out.open(QIODevice.WriteOnly)
    if img.isNull() or not img.save(out, "PNG"):
        raise ValueError("图片解码失败。")
    return "data:image/png;base64," + base64.b64encode(out.data()).decode()


def load_files(store, paths, parent, sources=None):
    results = []
    errors = []
    for path in map(Path, paths):
        try:
            if not path.is_file() or path.stat().st_size > library.MAX_FILE:
                raise ValueError("请选择不超过 128 MiB 的文件。")
            results.append(
                store.request(
                    "import",
                    parent=parent,
                    title=path.name,
                    data=path.read_bytes(),
                    generated=(sources or {}).get(str(path)) == "created",
                )
            )
        except Exception as exc:
            errors.append(
                path.name
                + " · "
                + (
                    str(exc)
                    if isinstance(exc, ValueError)
                    else "文件无法读取或分享包格式不正确"
                )
            )
    return {"ids": results, "errors": errors}


def export(store, key, target, pack):
    r = store.request("read", id=key)
    if pack or r["kind"] in {"folder", "space"}:
        data = store.request("bundle", id=key)
    elif r["kind"] in {"image", "file"}:
        data = store.request("binary", id=key)
    elif r["kind"] in {"slides", "site"}:
        data = publish.document(r)
    elif r["kind"] in {"sheet", "dashboard"}:
        out = io.StringIO()
        csv.writer(out).writerows(line.split("\t") for line in r["body"].splitlines())
        data = out.getvalue().encode("utf-8-sig")
    else:
        data = r["body"].encode()
    write(target, data)
    return True


def snapshot(store, key):
    r = store.request("read", id=key)
    if r["kind"] not in {"file", "image"}:
        raise ValueError("请选择一个文件。")
    root = store.path.parent / "attachments" / r["id"]
    root.mkdir(exist_ok=True, parents=True)
    file = root / clean_name(r["title"])
    write(file, store.request("binary", id=key))
    return str(file.absolute())


def chat_files(history, sid, before=None, limit=120):
    """只接受结构化的成果和附件，不从聊天文本猜测路径。"""
    window = history["message_window"](
        sid, before_index=before, limit=limit, content_limit=1
    )
    paths = {}
    for m in reversed(window["messages"]):
        if m.get("role") == "user":
            candidates = (
                m.get("_input_attachments") or m.get("_image_attachments") or []
            )
            source = "uploaded"
        else:
            candidates = [
                a.get("path") for a in m.get("artifacts") or [] if isinstance(a, dict)
            ]
            source = "created"
        for path in candidates:
            if (
                isinstance(path, str)
                and Path(path).is_absolute()
                and Path(path).is_file()
            ):
                paths.setdefault(path, source)
    return list(paths.items()), window.get("next_before_index") if window.get(
        "has_more_before"
    ) else None


def recent_files(history):
    """推荐只返回显示所需的元数据，文件内容由用户选择后再复制。"""
    found = {}
    for session in history["list"]()[:12]:
        sid = session.get("session_id")
        if not sid or any(
            session.get(k)
            for k in ("archived", "locked", "is_locked", "is_private", "temporary")
        ):
            continue
        try:
            rows, _ = chat_files(history, sid, limit=36)
        except (KeyError, ValueError, TypeError, RuntimeError, OSError):
            continue
        for path, source in rows:
            file = Path(path)
            if path in found or file.is_symlink() or file.name.startswith("."):
                continue
            try:
                status = file.stat()
            except OSError:
                continue
            if status.st_size > library.MAX_FILE:
                continue
            found[path] = dict(
                title=file.name,
                updated=status.st_mtime_ns // 1000000,
                size=status.st_size,
                source=source,
                session=session.get("title") or "未命名会话",
            )
        if len(found) >= 48:
            break
    return dict(sorted(found.items(), key=lambda entry: -entry[1]["updated"])[:48])
