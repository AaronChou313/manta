"""Opt-in management of one operator-selected Mihomo configuration."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

import yaml


def config():
    value = os.getenv("MANTA_CONFIG")
    return Path(value) if value and Path(value).is_absolute() else None


@contextmanager
def edit_lock(action):
    # The refresh hook acquires the same lock itself on Unix.
    if action == "refresh" or os.name != "posix":
        yield
        return
    import fcntl
    with config().with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def status():
    path = config()
    if not path:
        return None
    raw = path.read_bytes()
    doc = yaml.safe_load(raw)
    priority = doc.get("x-manta-priority", []) if os.getenv("MANTA_PRIORITY") == "1" else None
    rules = doc.get("rules", [])
    if priority and rules[:len(priority)] == priority:
        rules = rules[len(priority):]
    url = path.parent / "url"
    return dict(count=len(doc.get("proxies", [])), updated=path.stat().st_mtime,
                version=hashlib.sha256(raw).hexdigest(), rules=rules, priority=priority,
                backup=path.with_suffix(".previous").is_file(),
                refresh=bool(os.getenv("MANTA_REFRESH")),
                host=urlsplit(url.read_text().strip()).hostname if url.is_file() else None)


def write(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(raw)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def prepare(action, version, text):
    path = config()
    original = path.read_bytes()
    if hashlib.sha256(original).hexdigest() != version:
        raise ValueError("配置已变更，请刷新页面")
    backup = path.with_suffix(".previous")
    if action == "refresh":
        script = Path(os.environ["MANTA_REFRESH"])
        if not script.is_absolute():
            raise ValueError("需要刷新脚本的绝对路径")
        python = os.environ.get("MANTA_PYTHON", "python3" if getattr(sys, "frozen", False) else sys.executable)
        subprocess.run([python, str(script)], cwd=path.parent, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=150)
        if original != path.read_bytes():
            write(backup, original)
            return True
        return False
    if action == "restore":
        raw = backup.read_bytes()
    elif action in ("rules", "priority"):
        if action == "priority" and os.getenv("MANTA_PRIORITY") != "1":
            raise ValueError("刷新脚本未启用优先规则")
        rules = yaml.safe_load(text)
        if not isinstance(rules, list) or (not rules and action == "rules") or not all(isinstance(r, str) for r in rules):
            raise ValueError("需要非空 YAML 字符串列表")
        doc = yaml.safe_load(original)
        priority = doc.get("x-manta-priority", []) if os.getenv("MANTA_PRIORITY") == "1" else []
        if action == "priority":
            base = doc["rules"]
            if base[:len(priority)] != priority:
                raise ValueError("优先规则与配置不一致")
            doc["rules"] = rules + base[len(priority):]
            if rules:
                doc["x-manta-priority"] = rules
            else:
                doc.pop("x-manta-priority", None)
        else:
            doc["rules"] = priority + rules
        raw = yaml.safe_dump(doc, allow_unicode=True, sort_keys=False).encode()
    else:
        raise ValueError("未知操作")
    if raw == original:
        return False
    staged = path.with_suffix(".manta.yaml")
    write(staged, raw)
    try:
        subprocess.run([os.getenv("MANTA_BINARY", "mihomo"), "-d", str(path.parent),
                        "-f", str(staged), "-t"], timeout=45, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return staged
    except Exception:
        staged.unlink(missing_ok=True)
        raise
