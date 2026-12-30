"""用户显式开启的 Cloudflare Quick Tunnel，随服务或子进程退出清理。"""
from __future__ import annotations

import http.client
import json
import re
import secrets
import shutil
import subprocess
import threading
import time
from urllib.parse import urlsplit

_QUICK_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com\b")


def https_origin(value: str) -> str:
    """固定公网入口须为 HTTPS 根地址，避免路径、用户信息被带入配对链接。"""
    value = value.strip()
    if not value:
        return ""
    try:
        url = urlsplit(value)
        if (url.scheme == "https" and url.hostname and url.username is None
                and url.password is None and url.path in ("", "/") and not url.query
                and not url.fragment and not re.search(r"[\s\\#?]", value)):
            _ = url.port  # 拒绝无效端口
            return "https://" + url.netloc + "/"
    except ValueError:
        pass
    raise ValueError("请输入 HTTPS 根地址，例如 https://chat.example.com")


def _executable():
    # macOS 图形应用的 PATH 通常不含 Homebrew。
    for folder in (None, "/opt/homebrew/bin", "/usr/local/bin"):
        exe = shutil.which("cloudflared", path=folder)
        if exe:
            return exe
    return None


def _reachable(url, instance):
    """直接校验隧道背后的实例，不携带设备凭证，不跟随重定向。"""
    connection = http.client.HTTPSConnection(urlsplit(url).hostname, timeout=6)
    try:
        connection.request("GET", "/api/pairing", headers={"Cache-Control": "no-store"})
        response = connection.getresponse()
        if response.status != 200:
            return False
        data = json.loads(response.read(1024))
        return isinstance(data, dict) and data.get("instance") == instance
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        connection.close()


class QuickTunnel:
    def __init__(self, on_ready=None):
        self.instance = secrets.token_hex(16)
        self._on_ready = on_ready
        self._probe = None
        self._lock = threading.Lock()
        self._process = None
        self._url = ""
        self._status = ""

    def snapshot(self):
        with self._lock:
            return self._process is not None, self._url, self._status

    def start(self, port):
        with self._lock:
            if self._process is not None:
                return
            executable = _executable()
            if not executable:
                self._status = "未找到 cloudflared，请安装后重试"
                return
            try:
                proc = subprocess.Popen(
                    [executable, "tunnel", "--no-autoupdate", "--protocol", "http2", "--url", f"http://127.0.0.1:{port}"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, errors="replace",
                )
            except OSError as exc:
                self._status = f"隧道启动失败：{exc}"
                return
            self._process = proc
            self._url = ""
            self._status = "正在向 Cloudflare 申请临时地址…"
        threading.Thread(target=self._read, args=(proc,), name="mobile-remote-tunnel", daemon=True).start()

    def _read(self, proc):
        allocated_url = ""
        failure = ""
        try:
            with proc.stdout as stream:
                for line in stream:
                    match = _QUICK_URL.search(line)
                    with self._lock:
                        if self._process is not proc:
                            continue
                        if match:
                            allocated_url = match.group() + "/"
                            self._status = "已申请地址，正在连接 Cloudflare 节点…"
                        if allocated_url and "Registered tunnel connection" in line:
                            if not self._url and self._probe is None:
                                self._status = "节点已连接，正在验证公网地址…"
                                self._probe = threading.Event()
                                threading.Thread(target=self._verify, args=(self._probe, allocated_url),
                                                 name="mobile-remote-check", daemon=True).start()
                        elif "429" in line or "too many requests" in line.lower():
                            failure = "Cloudflare 临时地址申请过于频繁，请稍后重试或使用固定公网地址"
                        elif not failure and "failed to request quick tunnel" in line.lower():
                            failure = "Cloudflare 临时地址申请失败，请检查网络后重试"
                        elif "failed to dial" in line.lower() or "unable to establish connection" in line.lower():
                            self._cancel_probe()
                            self._status = "无法连接 Cloudflare 节点，正在重试。请检查出站端口 7844"
                            self._url = ""
        finally:
            code = proc.wait()
            with self._lock:
                if self._process is proc:
                    self._cancel_probe()
                    self._process = None
                    self._url = ""
                    self._status = failure or f"隧道已退出（{code}），请检查网络及 cloudflared 配置后重试"

    def _cancel_probe(self):
        if self._probe is not None:
            self._probe.set()
            self._probe = None

    def _verify(self, cancel, url):
        started = time.monotonic()
        delay = 2
        while not cancel.is_set():
            available = _reachable(url, self.instance)
            with self._lock:
                if self._probe is not cancel:
                    return
                if available:
                    if self._on_ready:
                        self._on_ready()
                    self._url = url
                    self._status = "已验证公网地址，可以连接"
                    self._probe = None
                    return
                elapsed = int(time.monotonic() - started)
                self._status = f"公网地址尚未可用，已等待 {elapsed} 秒，正在自动重试"
            cancel.wait(delay)
            delay = min(delay + 2, 15)

    def stop(self):
        with self._lock:
            self._cancel_probe()
            proc, self._process = self._process, None
            self._url = self._status = ""
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
