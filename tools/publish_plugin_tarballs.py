#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
publish_plugin_tarballs.py — 把 dist/ 里的插件包发布到 GitHub Releases

前置：先跑 tools/build_plugin_tarballs.py 生成 dist/<name>/ 与 tarball_index.json。

发布模型（每插件一个 release，独立版本节奏）：
    tag:  plugin-<name>-v<version>
    asset: <name>-<version>-<platform>.tar.gz
客户端按 marketplace.json 的 tarball 字段直链下载该 asset（sha256 已记录，可校验）。

用法：
    python tools/publish_plugin_tarballs.py --dry-run          # 只打印计划
    python tools/publish_plugin_tarballs.py --only see-now     # 发布单个插件
    python tools/publish_plugin_tarballs.py                    # 全部发布（已存在同名 asset 跳过）

鉴权：从 `git remote get-url origin` 解析 https://user:token@github.com/... 里的 token；
      没有 token（ssh remote）时读环境变量 GITHUB_TOKEN。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = REPO_ROOT / "dist"
INDEX_PATH = DIST_DIR / "tarball_index.json"
API_ROOT = "https://api.github.com"


def parse_remote() -> Tuple[str, str, str]:
    """解析 origin remote → (owner, repo, token)"""
    try:
        url = subprocess.check_output(
            ["git", "remote", "get-url", "origin"], cwd=REPO_ROOT, text=True
        ).strip()
    except subprocess.SubprocessError as e:
        raise SystemExit(f"无法读取 origin remote: {e}")
    m = re.search(r"https://(?:([^:/@]+):)?([^@]+)@github\.com/([^/]+)/([^/]+?)(?:\.git)?$", url)
    if m:
        _user, token, owner, repo = m.groups()
        return owner, repo, token or ""
    m2 = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?$", url)
    if m2:
        import os

        return m2.group(1), m2.group(2), os.environ.get("GITHUB_TOKEN", "")
    raise SystemExit(f"无法解析 GitHub 仓库: {url}")


def api(method: str, url: str, token: str, data: Optional[dict] = None, raw: Optional[bytes] = None):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "DriFox-plugin-publisher",
    }
    if token:
        headers["Authorization"] = f"token {token}"
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif raw is not None:
        body = raw
        headers["Content-Type"] = "application/octet-stream"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=120) as resp:
        payload = resp.read()
        return resp.status, (json.loads(payload) if payload else {})


def ensure_release(owner: str, repo: str, tag: str, name: str, version: str, token: str) -> dict:
    """创建 release；已存在则复用（409）"""
    url = f"{API_ROOT}/repos/{owner}/{repo}/releases"
    payload = {
        "tag_name": tag,
        "name": f"{name} v{version}",
        "body": f"插件 {name} v{version} 分发包（按平台，含依赖）。由 tools/publish_plugin_tarballs.py 发布。",
        "draft": False,
        "prerelease": False,
    }
    try:
        status, data = api("POST", url, token, data=payload)
        if status in (200, 201):
            return data
    except urllib.error.HTTPError as e:
        if e.code == 422:  # release 已存在
            _, data = api("GET", f"{url}/tags/{tag}", token)
            return data
        raise
    raise RuntimeError(f"创建 release 失败: {tag}")


def upload_asset(upload_url: str, file_path: Path, token: str) -> None:
    base = upload_url.split("{", 1)[0]
    url = f"{base}?name={urllib.parse.quote(file_path.name)}"
    api("POST", url, token, raw=file_path.read_bytes())

def _sha256_file(path: Path) -> str:
    """本地文件的 sha256"""
    sha = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()

def _sha256_of_asset(asset: dict, token: str) -> Optional[str]:
    """已发布 asset 的 sha256。

    优先用 API 返回的 digest 字段（GitHub 已为 asset 计算 sha256，
    格式 "sha256:<hex>"），避免为了比对而把几 MB 的包整个下载一遍。
    老接口/字段缺失时退回下载比对；下载失败返回 None（调用方按冲突处理）。
    """
    digest = str(asset.get("digest") or "")
    if digest.startswith("sha256:"):
        return digest.split(":", 1)[1]
    url = str(asset.get("url") or "")
    if not url:
        return None
    try:
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"token {token}",
                "Accept": "application/octet-stream",
                "User-Agent": "DriFox-plugin-publisher",
            },
        )
        sha = hashlib.sha256()
        with urllib.request.urlopen(req, timeout=120) as resp:
            for chunk in iter(lambda: resp.read(1024 * 1024), b""):
                sha.update(chunk)
        return sha.hexdigest()
    except urllib.error.HTTPError:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="发布插件 tarball 到 GitHub Releases")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不请求 API")
    ap.add_argument("--only", default="", help="只发布指定插件（逗号分隔）")
    args = ap.parse_args()

    if not INDEX_PATH.is_file():
        print(f"缺少构建索引：{INDEX_PATH}\n先运行 tools/build_plugin_tarballs.py")
        return 2
    raw_index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    index = raw_index.get("plugins") or {}
    only = {s.strip() for s in args.only.split(",") if s.strip()}

    owner, repo, token = parse_remote()
    print(f"仓库: {owner}/{repo} | token: {'有' if token else '缺失'}")
    if not args.dry_run and not token:
        print("缺少 token：ssh remote 需设置 GITHUB_TOKEN 环境变量")
        return 2

    planned = 0
    conflicts: list[str] = []
    failed: list[str] = []
    # 记录真正在远端存在的资产（同名同 sha 已存在，或本次上传成功），
    # 供结束时回写裁剪后的 tarball_index.json。
    # 若索引原样交给 generate_marketplace.py，冲突/缺文件的平台也会被写成
    # 带本地 sha 的 URL，客户端下载后 sha 校验必败或 404。
    confirmed: dict[str, dict] = {}
    for name, entry in sorted(index.items()):
        if only and name not in only:
            continue
        version = entry.get("version") or "0.0.0"
        tag = f"plugin-{name}-v{version}"
        assets = entry.get("tarball") or {}
        files = []
        for plat, meta in assets.items():
            url = str(meta.get("url") or "")
            fname = url.rsplit("/", 1)[-1]
            if not fname or fname == url:
                fname = f"{name}-{version}-{plat}.tar.gz"
            fpath = DIST_DIR / name / fname
            if not fpath.is_file():
                print(f"  [skip] 缺文件: {fpath}")
                failed.append(f"{name}/{plat}（缺本地文件 {fname}）")
                continue
            files.append((plat, meta, fpath))
        if not files:
            failed.append(f"{name}（无可用本地产物）")
            continue
        print(f"\n{name} v{version} → tag {tag}（{len(files)} 个包）")
        for _plat, _meta, f in files:
            print(f"    {f.name}  {f.stat().st_size/1048576:.2f} MB")
        planned += len(files)
        if args.dry_run:
            for plat, meta, _f in files:
                confirmed.setdefault(name, {})[plat] = meta
            continue
        try:
            rel = ensure_release(owner, repo, tag, name, version, token)
        except Exception as e:
            print(f"  [失败] 创建/获取 release {tag} 失败: {e}", file=sys.stderr)
            failed.append(f"{name}（release {tag} 异常: {e}）")
            continue
        upload_url = rel.get("upload_url") or ""
        if not upload_url:
            print("  [skip] 未取得 upload_url（release 可能已存在但无权限）")
            failed.append(f"{name}（未取得 upload_url）")
            continue
        existing = {a.get("name"): a for a in (rel.get("assets") or [])}
        for plat, meta, f in files:
            key = f"{tag}/{f.name}"
            try:
                old = existing.get(f.name)
                if old is not None:
                    # 产物不可变：同一 tag 下的 asset 一旦发布就不再改写。
                    # 客户端按 marketplace.json 里记录的 sha256 校验下载结果，覆盖同名
                    # asset 会让「已下载过旧包的客户端」校验失败、缓存与新清单互相矛盾。
                    local_sha = _sha256_file(f)
                    remote_sha = _sha256_of_asset(old, token)
                    if remote_sha is not None and remote_sha == local_sha:
                        print(f"    [跳过] 已发布且内容一致: {f.name}")
                        # 已存在且 sha 相同：远端实际 sha256 就是本地 sha
                        confirmed.setdefault(name, {})[plat] = meta
                        continue
                    print(
                        f"    [冲突] {f.name} 已存在且内容不同"
                        f"（远端 {str(remote_sha)[:12]} / 本地 {local_sha[:12]}）",
                        file=sys.stderr,
                    )
                    conflicts.append(key)
                    continue
                upload_asset(upload_url, f, token)
                print(f"    [上传] {f.name}")
                confirmed.setdefault(name, {})[plat] = meta
            except Exception as e:
                print(f"    [失败] 上传 {key} 异常: {e}", file=sys.stderr)
                failed.append(f"{key}（上传异常: {e}）")

    # 回写裁剪后的索引（只保留远端确认存在的资产），供紧接的
    # generate_marketplace.py 读取：它只应收录真正发布成功的 tarball。
    # dry-run 不改索引；若某插件全军覆没则从索引移除，让 generate 保留旧清单值。
    if not args.dry_run:
        pruned = {}
        for name, entry in index.items():
            if only and name not in only:
                pruned[name] = entry
                continue
            tb = confirmed.get(name)
            if tb:
                pruned[name] = {**entry, "tarball": tb}
        payload = {k: v for k, v in raw_index.items() if k != "plugins"}
        payload["plugins"] = pruned
        INDEX_PATH.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    if conflicts or failed:
        if conflicts:
            print(
                f"\n✗ {len(conflicts)} 个 asset 与已发布内容冲突，已拒绝覆盖并从本次索引剔除：\n  "
                + "\n  ".join(conflicts)
                + "\n\n产物不可变：请升插件版本号后重新构建发布。"
                "（其余未冲突插件已正常发布并将回填清单）",
                file=sys.stderr,
            )
        if failed:
            print(
                f"\n✗ {len(failed)} 个资产/插件发布失败，已从本次索引剔除：\n  "
                + "\n  ".join(failed),
                file=sys.stderr,
            )
        return 1
    print(f"\n完成：{planned} 个包{'(dry-run)' if args.dry_run else '已处理'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
