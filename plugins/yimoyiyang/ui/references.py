"""将题面参考图原样缓存为宿主可挂载的本地图片。"""

from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlparse

from PyQt5.QtCore import QBuffer, QIODevice
from PyQt5.QtGui import QImageReader

_EXTENSIONS = {b"png": ".png", b"jpeg": ".jpg", b"gif": ".gif", b"webp": ".webp", b"bmp": ".bmp"}
_ALLOWED_HOSTS = {"api.arenaofbias.icu", "media.arenaofbias.icu", "gallery.arenaofbias.icu"}
_MAX_TOTAL = 32 * 1024 * 1024


def download_references(http, urls: list[str], cache_dir: Path) -> list[str]:
    paths = []
    total = 0
    for url in dict.fromkeys(urls):
        target = urlparse(url)
        if target.scheme != "https" or target.netloc not in _ALLOWED_HOSTS:
            raise RuntimeError("参考图地址不在亿模亿样站点")
        if total >= _MAX_TOTAL:
            raise RuntimeError("参考图总大小超过 32 MiB")
        try:
            response = http(url, timeout=15.0, max_bytes=min(10 * 1024 * 1024, _MAX_TOTAL - total + 1), binary=True)
        except TypeError as exc:
            raise RuntimeError("当前 DriFox 版本不支持下载原图，请更新宿主或仅写入提示词") from exc
        if not isinstance(response, dict) or not response.get("ok") or response.get("status") != 200:
            raise RuntimeError(f"第 {len(paths) + 1} 张参考图下载失败")
        body = response.get("body")
        if response.get("truncated") or total + (len(body) if isinstance(body, bytes) else 0) > _MAX_TOTAL:
            raise RuntimeError("参考图超出下载大小限制")
        if not isinstance(body, bytes) or not body:
            raise RuntimeError("宿主未返回参考图原始数据")
        total += len(body)
        buffer = QBuffer()
        buffer.setData(body)
        buffer.open(QIODevice.ReadOnly)
        extension = _EXTENSIONS.get(bytes(QImageReader.imageFormat(buffer)))
        if not extension:
            raise RuntimeError(f"第 {len(paths) + 1} 张参考图不是受支持的图片")
        cache_dir.mkdir(parents=True, exist_ok=True)
        path = cache_dir / (sha256(body).hexdigest() + extension)
        if not path.is_file():
            with NamedTemporaryFile(dir=cache_dir, delete=False) as file:
                temp = Path(file.name)
                try:
                    file.write(body)
                    file.close()
                    temp.replace(path)
                finally:
                    temp.unlink(missing_ok=True)
        paths.append(str(path))
    return list(dict.fromkeys(paths))
