"""Profile editing, staged downloads and encrypted, merge-only backups."""
import asyncio
import base64
import difflib
import json
import time
import uuid
from urllib.parse import urlsplit

import httpx
import pyrage
import yaml
from fastapi import HTTPException

if __package__:
    from . import profiles as lib
else:
    import profiles as lib

pending = {}


def encode(data, password):
    raw = json.dumps({"format": 1, "items": data["items"], "rules": data.get("global_rules", []), "sets": data.get("rule_sets", {})}).encode()
    return pyrage.passphrase.encrypt(raw, password)


def decode(blob, password):
    backup = json.loads(pyrage.passphrase.decrypt(blob, password))
    if backup["format"] != 1 or not isinstance(backup["items"], dict):
        raise ValueError()
    return backup


async def archive(action, body, data):
    password = body["password"]
    if len(password) < 10:
        raise HTTPException(422, "备份口令至少 10 个字符")
    upload = action in ("backup", "push")
    if upload:
        raw = await asyncio.to_thread(encode, data, password)
    if action in ("push", "pull"):
        url = body["url"]
        target = urlsplit(url)
        if target.scheme != "https" or not target.hostname or target.username:
            raise HTTPException(422, "请填写 HTTPS WebDAV 文件地址")
        auth = (body["user"], body["token"]) if body.get("user") else None
        async with httpx.AsyncClient(auth=auth, trust_env=False, timeout=40) as client:
            if upload:
                response = await client.put(url, content=raw)
            else:
                response = await client.get(url)
                raw = response.content
            response.raise_for_status()
    if upload:
        return {"file": base64.b64encode(raw).decode()} if action == "backup" else {"ok": True}
    if action == "restore":
        raw = base64.b64decode(body["file"], validate=True)
    if len(raw) > 64000000:
        raise ValueError()
    backup = await asyncio.to_thread(decode, raw, password)
    count = 0
    for row in backup["items"].values():
        if any(all(row.get(k) == r.get(k) for k in ("url", "source", "overrides", "age_key"))
               for r in data["items"].values()):
            continue
        lib.parse_yaml_config(row["source"])
        if not isinstance(row.get("name"), str) or not isinstance(row.get("updated"), (float, int)):
            raise ValueError()
        row.update(interval=0, failed=False)
        data["items"][uuid.uuid4().hex] = row
        count += 1
    for name, rules in backup.get("sets", {}).items():
        if isinstance(rules, list) and all(isinstance(v, str) for v in rules):
            data.setdefault("rule_sets", {}).setdefault(name, rules)
    if not data.get("active") and not data.get("global_rules"):
        data["global_rules"] = backup.get("rules", [])
    lib.save_library(data)
    return {"count": count}


async def handle(action, body):
    try:
        if action == "parse":
            return {"doc": json.loads(json.dumps(lib.parse_yaml_config(body["text"] or "{}"), allow_nan=False))}
        if action == "yaml":
            return {"text": yaml.safe_dump(body["doc"], allow_unicode=True, sort_keys=False)}
        data = lib.load_library()
        if action in ("backup", "restore", "push", "pull"):
            return await archive(action, body, data)
        if action == "sets":
            name = body["name"].strip()
            if not name or len(name) > 80:
                raise ValueError()
            sets = data.setdefault("rule_sets", {})
            rules = body.get("rules")
            if rules is None:
                sets.pop(name, None)
            elif isinstance(rules, list) and all(isinstance(v, str) for v in rules):
                sets[name] = rules
            else:
                raise ValueError()
            lib.save_library(data)
            return {"sets": sets}
        if action == "global":
            rules = body["rules"]
            if not isinstance(rules, list) or not all(isinstance(r, str) for r in rules):
                raise ValueError()
            for pid, row in data["items"].items():
                source = lib.effective(row["source"], row.get("overrides"), rules)
                await lib.validate_and_apply(source, False, pid)
            pid = data.get("active")
            if pid:
                row = data["items"][pid]
                await lib.validate_and_apply(lib.effective(row["source"], row.get("overrides"), rules), True, pid)
            data["global_rules"] = rules
            lib.save_library(data)
            return {"ok": True}
        pid = body["id"]
        row = data["items"][pid]
        if action == "preview":
            source, usage = await lib.download_subscription(row["url"], row.get("age_key", ""))
            await lib.validate_and_apply(lib.effective(source, row.get("overrides")), False, pid)
            diff = difflib.unified_diff(row["source"].splitlines(), source.splitlines(), n=1)
            import itertools
            lines = list(itertools.islice(diff, 301))
            for key in list(pending):
                if time.monotonic() - pending[key][1] > 300:
                    del pending[key]
            if len(pending) >= 8:
                pending.pop(next(iter(pending)))
            pending[pid] = (row["updated"], time.monotonic(), source, usage)
            return {"lines": lines[:300], "more": len(lines)>300}
        if action == "accept":
            stamp, start, source, usage = pending.pop(pid)
            if stamp != row["updated"] or time.monotonic() - start > 300:
                raise HTTPException(409, "预览已失效，请重新同步")
            await lib.replace_source(data, pid, source, row.get("overrides", []))
            row.update(updated=time.time(), usage=usage, failed=False)
            lib.save_library(data)
            return {"ok": True}
        raise ValueError()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "操作失败，请检查文件、凭据、网络或预览有效期") from None
