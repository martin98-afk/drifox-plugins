"""Gradio 公开 HTTP 接口。只传入用户在本次表单中指定的数据。"""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

import httpx

HUB = "https://huggingface.co"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*")
MAX_JSON = 12 * 1024 * 1024
MAX_FILE = 256 * 1024 * 1024


def normalize(value):
    """允许作者/名称、Space 首页和用户指定的应用根地址。"""
    text = value.strip().rstrip("/")
    if NAME.fullmatch(text):
        return text
    parts = urlsplit(text)
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or parts.query
        or parts.fragment
        or any(c.isspace() or c == "\\" for c in text)
        or parts.port == 0
    ):
        raise ValueError("请填作者/应用名、Space 首页或不带凭据和参数的 HTTP(S) 根地址。")
    if parts.hostname in {"huggingface.co", "www.huggingface.co"}:
        repo = parts.path.removeprefix("/spaces/")
        if parts.path.startswith("/spaces/") and NAME.fullmatch(repo):
            return repo
        raise ValueError("需要具体的 Space 首页，如 huggingface.co/spaces/gradio/hello_world。")
    return text


def _check(stop):
    if stop.is_set():
        raise InterruptedError("已停止等待。远端任务可能仍在运行。")


def _ok(response):
    if response.is_redirect:
        raise ValueError("应用发生重定向，请使用最终应用地址。")
    response.raise_for_status()


def _read(response, stop, limit=MAX_JSON):
    _ok(response)
    raw = bytearray()
    for chunk in response.iter_bytes():
        _check(stop)
        raw.extend(chunk)
        if len(raw) > limit:
            raise ValueError("应用响应过大，请使用原版网页。")
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise ValueError("应用未返回有效 JSON，请确认应用已唤醒并开放接口。") from exc


def search(query, stop):
    params = {"filter": "gradio", "limit": 40, "sort": "likes", "direction": -1}
    if query.strip():
        params["search"] = query.strip()
    with httpx.stream("GET", HUB + "/api/spaces", params=params, timeout=18) as response:
        rows = _read(response, stop)
    return [
        (row["id"], int(row.get("likes") or 0))
        for row in rows
        if row.get("sdk") == "gradio" and NAME.fullmatch(row.get("id", ""))
    ]


def resolve(value, stop):
    key = normalize(value)
    if not NAME.fullmatch(key):
        return key
    with httpx.stream("GET", HUB + "/api/spaces/" + key, timeout=20) as res:
        detail = _read(res, stop)
    host = detail.get("host") or ""
    if not re.fullmatch(r"https://[a-zA-Z0-9-]+\.hf\.space/?", host):
        raise ValueError("没有找到公开的 Space 运行地址，请检查名称或直接输入应用地址。")
    return host.rstrip("/")


def _client(base):
    local = urlsplit(base).hostname in {"localhost", "127.0.0.1", "::1"}
    return httpx.Client(timeout=httpx.Timeout(90, connect=15), trust_env=not local)


def describe(base, stop):
    with _client(base) as client:
        for prefix in ("/gradio_api", ""):
            _check(stop)
            with client.stream("GET", base + prefix + "/info", timeout=30) as res:
                if res.status_code == 404 and prefix:
                    continue
                info = _read(res, stop)
            methods = info.get("named_endpoints") if isinstance(info, dict) else None
            if not isinstance(methods, dict):
                raise ValueError("未找到命名接口，请使用原版网页。")
            available = {
                name: spec
                for name, spec in methods.items()
                if isinstance(spec, dict)
                and re.fullmatch(r"/[\w.-]+(?:/[\w.-]+)*", name)
                and ".." not in name
                and isinstance(spec.get("parameters"), list)
            }
            if not available:
                raise ValueError("此应用未开放可调用的命名接口。")
            return base + prefix, available


def _upload(client, api, path, stop):
    if not path.is_file() or path.stat().st_size > MAX_FILE:
        raise ValueError("附件不存在或超过 256 MiB。")
    with (
        path.open("rb") as source,
        client.stream("POST", api + "/upload", files={"files": (path.name, source)}) as res,
    ):
        names = _read(res, stop)
    if not isinstance(names, list) or not names or not isinstance(names[0], str):
        raise ValueError("文件上传失败。")
    return {"path": names[0], "orig_name": path.name, "meta": {"_type": "gradio.FileData"}}


def events(lines, stop, progress):
    event = ""
    for line in lines:
        _check(stop)
        if line.startswith("event:"):
            event = line[6:].strip()
        if not line.startswith("data:") or event == "heartbeat":
            continue
        if len(line) > MAX_JSON:
            raise ValueError("输出太大，请使用原版网页。")
        if event == "error":
            raise ValueError("应用执行失败，请检查参数或在原网页查看详情。")
        if event == "generating":
            progress("应用正在生成结果…")
        if event == "complete":
            return json.loads(line[5:])
    raise ValueError("连接提前结束，未收到完成事件。")


def predict(api, endpoint, values, stop, progress):
    with _client(api) as client:
        data = []
        for value in values:
            _check(stop)
            if isinstance(value, Path):
                progress("正在上传 " + value.name)
                value = _upload(client, api, value, stop)
            data.append(value)
        _check(stop)
        progress("正在提交 " + endpoint)
        url = api + "/call" + endpoint
        with client.stream("POST", url, json={"data": data}) as res:
            event_id = _read(res, stop).get("event_id", "")
        if not re.fullmatch(r"[\w-]+", event_id):
            raise ValueError("应用没有返回有效任务编号。")
        _check(stop)
        progress("已提交，等待应用返回结果…")
        with client.stream("GET", url + "/" + event_id) as res:
            _ok(res)
            return events(res.iter_lines(), stop, progress)


def files(api, value):
    """只收集当前服务提供的同源下载链接，绝不打开响应中的本机路径。"""
    links = {}
    origin = urlsplit(api)

    def file_link(url):
        if not isinstance(url, str) or not url or "\\" in url:
            return None
        try:
            link = urljoin(api + "/", url)
            parsed = urlsplit(link)
        except ValueError:
            return None
        if parsed[:2] == origin[:2] and parsed.path.startswith(origin.path + "/file="):
            return link
        return None

    def collect(item):
        if isinstance(item, list):
            for part in item:
                collect(part)
        if not isinstance(item, dict):
            return
        path = item.get("path")
        url = item.get("url")
        if isinstance(path, str) and path:
            meta = item.get("meta")
            if not url and isinstance(meta, dict) and meta.get("_type") == "gradio.FileData":
                url = api + "/file=" + quote(path, safe="/")
            link = file_link(url)
            if link:
                links[link] = Path(str(item.get("orig_name") or path).replace("\\", "/")).name or "结果文件"
        for part in item.values():
            collect(part)

    collect(value)
    return links


def download(url, destination, stop):
    with _client(url) as client, client.stream("GET", url) as res:
        _ok(res)
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as out:
            tmp = Path(out.name)
            try:
                for chunk in res.iter_bytes():
                    _check(stop)
                    if out.tell() + len(chunk) > MAX_FILE:
                        raise ValueError("结果超过 256 MiB，请用原网页下载。")
                    out.write(chunk)
                out.close()
                _check(stop)
                tmp.replace(destination)
            finally:
                out.close()
                tmp.unlink(missing_ok=True)
    return destination


def summary(result, returns):
    """默认展示用户可读的输出。服务器内部路径只在切换原始数据时显示。"""
    parts = []
    items = result if isinstance(result, list) else [result]
    for index, value in enumerate(items):
        title = returns[index].get("label") if index < len(returns) and isinstance(returns[index], dict) else None
        if isinstance(value, str):
            text = value
        elif isinstance(value, dict) and isinstance(value.get("path"), str):
            text = "文件 · " + str(value.get("orig_name") or Path(value["path"]).name)
        else:
            text = json.dumps(value, ensure_ascii=False, indent=2)
        parts.append(f"{title}　{text}" if title and len(items) > 1 else text)
    return "\n\n".join(parts)
