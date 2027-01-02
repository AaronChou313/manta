"""Profile library & subscription management for standalone Mac Mihomo Web."""
from __future__ import annotations

import asyncio
import json
import os
import re
import ipaddress
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pyrage
import httpx
import yaml
from fastapi import HTTPException

if __package__:
    from . import broker, attached, portable
else:
    import broker, attached, portable

STATE_DIR = Path(os.getenv("MIHOMO_WEB_STATE", "~/.config/mihomo-web")).expanduser()
LIBRARY_PATH = STATE_DIR / "profiles.json"
MAX_SIZE = 3_000_000


def private_host(host):
    suffixes = os.getenv("MIHOMO_WEB_PRIVATE_DOMAINS", "").lower().split(",")
    if host == "localhost" or any(x and (host == x or host.endswith("." + x)) for x in suffixes):
        return True
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return False


def external_library():
    return bool(portable.controller and attached.library_enabled())


def _ensure_library() -> None:
    STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)


def load_library() -> dict[str, Any]:
    _ensure_library()
    if not LIBRARY_PATH.exists():
        return {"items": {}, "active": None}
    try:
        data = json.loads(LIBRARY_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("items"), dict):
            if external_library():
                data["active"] = attached.selection()
            return data
    except (OSError, ValueError):
        raise HTTPException(500, "无法读取配置库，已停止写入") from None
    raise HTTPException(500, "配置库格式无效")


def save_library(data: dict[str, Any]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = LIBRARY_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(LIBRARY_PATH)


def parse_userinfo(header: str | None) -> dict[str, Any]:
    if not header:
        return {}
    out: dict[str, int] = {}
    for k, v in re.findall(r"(upload|download|total|expire)\s*=\s*(\d+)", header, re.I):
        out[k.lower()] = int(v)
    return out


def decode_subscription(resp, key):
    raw = resp.content
    if len(raw) > MAX_SIZE * 2:
        raise HTTPException(413, "订阅过大")
    if raw.startswith((b"age-encryption.org/", b"-----BEGIN AGE ENCRYPTED FILE-----")):
        try:
            identity = pyrage.x25519.Identity.from_str(key.strip())
            return pyrage.decrypt(raw, [identity]).decode("utf-8")
        except Exception:
            raise HTTPException(422, "age 解密失败，请检查 X25519 私钥") from None
    if key:
        raise HTTPException(422, "已指定 age 私钥，拒绝未加密的响应")
    return resp.text


async def download_subscription(url: str, key="") -> tuple[str, dict[str, Any]]:
    parsed = urlsplit(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(422, "请输入有效的 HTTP(S) 订阅链接")
    headers = {"User-Agent": "clash.meta/MihomoWeb"}
    is_private = private_host(parsed.hostname)
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=25.0, follow_redirects=True) as client:
            resp = await client.get(url.strip(), headers=headers)
        resp.raise_for_status()
        text = decode_subscription(resp, key)
        if len(text.encode("utf-8")) > MAX_SIZE:
            raise HTTPException(413, "配置文件体积过大")
        return text, parse_userinfo(resp.headers.get("subscription-userinfo"))
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        if not is_private:
            # Retry via local Mihomo proxy if direct failed
            try:
                async with httpx.AsyncClient(
                    proxy=broker.proxy_url(), trust_env=False, timeout=25.0, follow_redirects=True
                ) as client:
                    resp = await client.get(url.strip(), headers=headers)
                resp.raise_for_status()
                if len(resp.content) > MAX_SIZE:
                    raise HTTPException(413, "配置文件体积过大")
                return decode_subscription(resp, key), parse_userinfo(resp.headers.get("subscription-userinfo"))
            except httpx.HTTPError:
                pass
        raise HTTPException(502, "订阅下载失败，请检查地址和网络") from None


def parse_yaml_config(text: str) -> dict[str, Any]:
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise HTTPException(422, "YAML 格式错误，请检查缩进和字段") from exc
    if not isinstance(doc, dict):
        raise HTTPException(422, "配置内容必须是标准 Clash / Mihomo YAML 对象")
    return doc


def summarize_profile(pid: str, row: dict[str, Any], active_id: str | None) -> dict[str, Any]:
    counts = {"groups": 0, "proxies": 0, "rules": 0}
    try:
        doc = yaml.load(row.get("source") or "", Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        if isinstance(doc, dict):
            counts["groups"] = len(doc.get("proxy-groups") or [])
            counts["proxies"] = len(doc.get("proxies") or [])
            counts["rules"] = len(doc.get("rules") or [])
    except Exception:
        pass
    usage = row.get("usage") or {}
    return {
        "id": pid,
        "name": row.get("name") or pid,
        "url": row.get("url") or "",
        "remote": bool(row.get("url")),
        "active": pid == active_id,
        "updated": row.get("updated") or 0,
        "usage": usage,
        "encrypted": bool(row.get("age_key")),
        "size": len(row.get("source", "").encode()),
        "counts": counts,
        "interval": row.get("interval", 0),
        "overrides": row.get("overrides", []),
        "failed": row.get("failed", False),
        "history": [v["updated"] for v in row.get("history", [])],
    }


def list_profiles() -> dict[str, Any]:
    data = load_library()
    active = data.get("active")
    items = [summarize_profile(pid, row, active) for pid, row in data["items"].items()]
    items.sort(key=lambda x: (not x["active"], -(x["updated"] or 0)))
    for item in items:
        item.pop("url", None)
    return {"active": active, "items": items, "global_rules": data.get("global_rules", []), "sets": data.get("rule_sets", {})}


async def validate_and_apply(text: str, apply_now: bool, pid="preview") -> dict[str, Any]:
    parsed = parse_yaml_config(text)
    if external_library():
        await attached.switch(pid, parsed, apply_now)
        return parsed
    await broker.engine_validate(parsed)
    if apply_now:
        await broker.engine_control("apply", parsed)
    return parsed


def effective(source, overrides, global_rules=None):
    if global_rules is None:
        global_rules = load_library().get("global_rules", [])
    overrides = global_rules + (overrides or [])
    if not overrides:
        return source
    doc = parse_yaml_config(source)
    rules = doc.get("rules", ["MATCH,DIRECT"])
    if not isinstance(rules, list):
        raise HTTPException(422, "rules 必须是列表")
    doc["rules"] = overrides + rules
    return yaml.safe_dump(doc, allow_unicode=True, sort_keys=False)


async def replace_source(data, pid, source, overrides):
    row = data["items"][pid]
    before = row.get("overrides", [])
    if (source, overrides) == (row["source"], before):
        return False
    await validate_and_apply(effective(source, overrides), data.get("active") == pid, pid)
    old = dict(source=row["source"], overrides=before, updated=row["updated"])
    row.update(source=source, overrides=overrides, history=[old] + row.get("history", [])[:4])
    return True


async def restore(pid, stamp):
    data = load_library()
    row = data["items"].get(pid, {})
    old = next((v for v in row.get("history", []) if v["updated"] == stamp), None)
    if not old:
        raise HTTPException(409, "版本已变化，请刷新")
    await replace_source(data, pid, old["source"], old["overrides"])
    row.update(updated=time.time(), interval=0)
    save_library(data)
    return {"ok": True}


async def scheduled(lock):
    while True:
        await asyncio.sleep(60)
        try:
            items = load_library()["items"]
        except HTTPException:
            continue
        for pid in items:
            async with lock:
                try:
                    row = load_library()["items"].get(pid, {})
                    hours = row.get("interval")
                    if not hours or not row.get("url"):
                        continue
                    if time.time() < max(row["updated"], row.get("attempt", 0)) + hours * 3600:
                        continue
                    await refresh_profile(pid)
                except Exception:
                    try:
                        data = load_library()
                        data["items"][pid].update(failed=True, attempt=time.time())
                        save_library(data)
                    except (HTTPException, KeyError, OSError):
                        continue


async def create_profile(name: str, url: str | None, text: str | None, interval=None, overrides=None, age_key=None) -> dict[str, Any]:
    usage: dict[str, Any] = {}
    clean_url = (url or "").strip() or None
    if clean_url and not text:
        source, usage = await download_subscription(clean_url, age_key)
    elif text:
        source = text
    else:
        raise HTTPException(422, "请提供订阅链接或 YAML 配置文本")
    await validate_and_apply(effective(source, overrides or []), apply_now=False)
    data = load_library()
    pid = uuid.uuid4().hex
    label = (name or "").strip() or (urlsplit(clean_url).hostname if clean_url else f"配置 {len(data['items']) + 1}")
    data["items"][pid] = {
        "name": label,
        "interval": (interval or 0) if clean_url else 0, "overrides": overrides or [],
        "source": source,
        "url": clean_url, "age_key": age_key or "",
        "usage": usage,
        "updated": time.time(),
    }
    save_library(data)
    return summarize_profile(pid, data["items"][pid], data.get("active"))


async def update_profile(pid: str, name: str | None, url: str | None, text: str | None, interval=None, overrides=None, age_key=None) -> dict[str, Any]:
    data = load_library()
    row = data["items"].get(pid)
    if not row:
        raise HTTPException(404, "配置不存在")
    new_url = row.get("url") if url is None else (url.strip() or None)
    key = row.get("age_key", "") if age_key is None else age_key
    new_source = row["source"]
    usage = row.get("usage") or {}
    if text is not None and text.strip():
        new_source = text
    elif new_url and (new_url != row.get("url") or key != row.get("age_key", "")):
        new_source, usage = await download_subscription(new_url, key)
    await replace_source(data, pid, new_source, row.get("overrides", []) if overrides is None else overrides)
    if interval is not None:
        row["interval"] = interval if new_url else 0
    if name is not None and name.strip():
        row["name"] = name.strip()
    row["age_key"] = key if new_url else ""
    row["url"] = new_url
    row["source"] = new_source
    row["usage"] = usage
    row["updated"] = time.time()
    save_library(data)
    return summarize_profile(pid, row, data.get("active"))


def compare_rules(pid):
    data = load_library()

    def rules(key):
        if key is None:
            return attached.status()["rules"] if external_library() else []
        row = data["items"].get(key)
        if not row:
            raise HTTPException(404, "配置不存在")
        return row.get("overrides", []) + (parse_yaml_config(row["source"]).get("rules") or [])

    import difflib
    previous, target = rules(data.get("active")), rules(pid)
    changes = list(difflib.unified_diff(previous, target, "当前配置", "目标配置",
                                        n=1, lineterm=""))
    return {"before": len(previous), "after": len(target), "diff": changes[:300],
            "truncated": len(changes) > 300}


async def activate_profile(pid: str) -> dict[str, Any]:
    if external_library() and pid == "system":
        await attached.switch(None, None, True)
        return {"ok": True, "active": None}
    data = load_library()
    row = data["items"].get(pid)
    if not row:
        raise HTTPException(404, "配置不存在")
    await validate_and_apply(effective(row["source"], row.get("overrides")), apply_now=True, pid=pid)
    data["active"] = pid
    save_library(data)
    return {"ok": True, "active": pid}


async def refresh_profile(pid: str) -> dict[str, Any]:
    data = load_library()
    row = data["items"].get(pid)
    if not row:
        raise HTTPException(404, "配置不存在")
    if not row.get("url"):
        raise HTTPException(400, "此配置没有远程订阅地址")
    new_source, usage = await download_subscription(row["url"], row.get("age_key", ""))
    changed = await replace_source(data, pid, new_source, row.get("overrides", []))
    row["failed"] = False
    row["usage"] = usage
    row["updated"] = time.time()
    save_library(data)
    return {"ok": True, "changed": changed, "profile": summarize_profile(pid, row, data.get("active"))}


async def delete_profile(pid: str) -> dict[str, Any]:
    data = load_library()
    if pid not in data["items"]:
        raise HTTPException(404, "配置不存在")
    if data.get("active") == pid:
        raise HTTPException(409, "当前正在使用的配置无法直接删除，请先切换其他配置")
    del data["items"][pid]
    save_library(data)
    return {"ok": True}
