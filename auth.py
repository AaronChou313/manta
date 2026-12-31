"""Optional scrypt login authentication and private-LAN access guard for Manta."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time

COOKIE_NAME = "manta_session"
SESSION_TTL = 86400
MAX_SESSIONS = 64
FAIL_WINDOW = 300
MAX_FAILS = 5
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1

PRIVATE_NETS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


def is_private_client(host: str | None) -> bool:
    if not host:
        return False
    try:
        addr = ipaddress.ip_address(host.split("%", 1)[0])
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        return any(addr in net for net in PRIVATE_NETS)
    except ValueError:
        return False


def auth_file(state_dir: Path) -> Path:
    return Path(state_dir) / "auth.json"


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    raw_salt = salt if salt is not None else secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=raw_salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=32,
    )
    return raw_salt.hex(), derived.hex()


def set_credentials(state_dir: Path, username: str, password: str) -> Path:
    user = username.strip()
    if not user or len(user) > 64 or any(ord(c) < 32 for c in user):
        raise ValueError("用户名无效（1-64 字符）")
    if not password or len(password) < 4 or len(password) > 128:
        raise ValueError("密码长度需在 4-128 字符之间")
    root = Path(state_dir)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    salt_hex, hash_hex = hash_password(password)
    payload = {
        "username": user,
        "salt": salt_hex,
        "hash": hash_hex,
        "n": SCRYPT_N,
        "r": SCRYPT_R,
        "p": SCRYPT_P,
    }
    target = auth_file(root)
    fd, tmp_name = tempfile.mkstemp(dir=str(root), prefix=".auth-")
    try:
        os.chmod(tmp_name, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, target)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    return target


def load_credentials(state_dir: Path) -> dict | None:
    path = auth_file(state_dir)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (
            isinstance(data, dict)
            and isinstance(data.get("username"), str)
            and data["username"]
            and isinstance(data.get("salt"), str)
            and isinstance(data.get("hash"), str)
        ):
            return data
    except (OSError, ValueError):
        return None
    return None


def verify_credentials(record: dict, username: str, password: str) -> bool:
    if not record or not username or not password:
        return False
    try:
        salt = bytes.fromhex(record["salt"])
        n = int(record.get("n", SCRYPT_N))
        r = int(record.get("r", SCRYPT_R))
        p = int(record.get("p", SCRYPT_P))
        derived = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32
        ).hex()
    except (ValueError, TypeError):
        return False
    user_ok = hmac.compare_digest(record["username"], username.strip())
    pass_ok = hmac.compare_digest(record["hash"], derived)
    return user_ok and pass_ok


class AuthManager:
    def __init__(self, state_dir: Path, enabled: bool = False, lan_web: bool = False):
        self.state_dir = Path(state_dir)
        self.enabled = bool(enabled or lan_web)
        self.lan_web = bool(lan_web)
        self._lock = threading.Lock()
        self._sessions: dict[str, tuple[str, float]] = {}
        self._failures: dict[str, list[float]] = {}

    def configured(self) -> bool:
        return load_credentials(self.state_dir) is not None

    def _prune(self, now: float) -> None:
        expired = [k for k, (_, exp) in self._sessions.items() if exp <= now]
        for k in expired:
            self._sessions.pop(k, None)
        for ip in list(self._failures):
            recent = [t for t in self._failures[ip] if now - t < FAIL_WINDOW]
            if recent:
                self._failures[ip] = recent
            else:
                self._failures.pop(ip, None)

    def authenticate(self, username: str, password: str, client_ip: str) -> tuple[int, str | None, str]:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            fails = self._failures.get(client_ip, [])
            if len(fails) >= MAX_FAILS:
                return 429, None, "登录失败次数过多，请 5 分钟后再试"
        record = load_credentials(self.state_dir)
        if not record:
            return 503, None, "服务端尚未配置登录凭据（请先运行 manta --set-auth）"
        ok = verify_credentials(record, username, password)
        with self._lock:
            now = time.monotonic()
            if not ok:
                self._failures.setdefault(client_ip, []).append(now)
                return 401, None, "用户名或密码错误"
            self._failures.pop(client_ip, None)
            self._prune(now)
            if len(self._sessions) >= MAX_SESSIONS:
                oldest = min(self._sessions, key=lambda k: self._sessions[k][1])
                self._sessions.pop(oldest, None)
            token = secrets.token_urlsafe(32)
            self._sessions[token] = (record["username"], now + SESSION_TTL)
            return 200, token, record["username"]

    def verify_session(self, token: str | None) -> str | None:
        if not token:
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._sessions.get(token)
            if not entry:
                return None
            user, exp = entry
            if exp <= now:
                self._sessions.pop(token, None)
                return None
            return user

    def logout(self, token: str | None) -> None:
        if not token:
            return
        with self._lock:
            self._sessions.pop(token, None)
