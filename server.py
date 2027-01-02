"""Standalone Manta (FlClash-inspired UI)."""
from __future__ import annotations

import asyncio
import json
from fastapi import Request
import os
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import uvicorn
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

if __package__:
    from . import workspace, attached, auth as auth_mod, broker, portable, profiles, system_proxy
    from .telemetry import Telemetry
else:
    import workspace, attached, auth as auth_mod, broker, portable, profiles, system_proxy
    from telemetry import Telemetry

PORT = int(os.getenv("MIHOMO_WEB_PORT", "9787"))
GATEWAY = os.getenv("MIHOMO_WEB_GATEWAY", "")
PUBLIC_HOST = os.getenv("MIHOMO_WEB_HOST", "")
LAN_HOST = os.getenv("MIHOMO_WEB_LAN_HOST", "127.0.0.1")
AUTH = auth_mod.AuthManager(
    profiles.STATE_DIR,
    enabled=os.getenv("MIHOMO_WEB_AUTH", "") == "1",
    lan_web=os.getenv("MIHOMO_WEB_LAN_WEB", "") == "1",
)
AUTH_EXEMPT_API = {"/api/auth/status", "/api/auth/login", "/api/auth/logout"}
STATIC_DIR = Path(__file__).resolve().parent / "static"
telemetry = Telemetry()
LOCK = asyncio.Lock()
DELAY_SEM = asyncio.Semaphore(5)


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.start()
    task = None if portable.controller and not profiles.external_library() else asyncio.create_task(profiles.scheduled(LOCK))
    try:
        yield
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await telemetry.stop()


app = FastAPI(title="Mihomo Web", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


profiles.STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
@app.middleware("http")
async def protect(request: Request, call_next):
    if portable.controller and not profiles.external_library() and request.url.path.startswith("/api/profiles") and (request.url.path != "/api/profiles" or request.method != "GET"):
        return Response(status_code=403)
    host = request.headers.get("host", "")
    client_ip = request.client.host if request.client else ""
    local = client_ip in ("127.0.0.1", "::1") and host in (f"localhost:{PORT}", f"127.0.0.1:{PORT}", f"[::1]:{PORT}")
    if request.headers.get("sec-fetch-site") == "cross-site" and request.url.path.startswith("/api/"):
        return Response(status_code=403)
    if not local:
        if AUTH.lan_web:
            if not auth_mod.is_private_client(client_ip) or not host or any(c.isspace() for c in host):
                return Response(status_code=403)
        elif not GATEWAY or not PUBLIC_HOST or host != PUBLIC_HOST or client_ip != GATEWAY:
            return Response(status_code=403)
    if request.method not in ("GET", "HEAD") and request.headers.get("x-mihomo-web") != "mihomo":
        return Response(status_code=403)
    if AUTH.enabled and request.url.path.startswith("/api/") and request.url.path not in AUTH_EXEMPT_API:
        if not AUTH.verify_session(request.cookies.get(auth_mod.COOKIE_NAME)):
            return Response(
                content=json.dumps({"detail": "请先登录"}, ensure_ascii=False),
                status_code=401,
                media_type="application/json",
                headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"},
            )
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


@app.get("/api/auth/status")
async def auth_status(request: Request):
    if not AUTH.enabled:
        return {"enabled": False, "authenticated": True, "username": None}
    user = AUTH.verify_session(request.cookies.get(auth_mod.COOKIE_NAME))
    return {"enabled": True, "authenticated": bool(user), "username": user}


@app.post("/api/auth/login")
async def auth_login(body: LoginBody, request: Request, response: Response):
    if not AUTH.enabled:
        return {"ok": True, "username": None}
    client_ip = request.client.host if request.client else ""
    status, token, msg = AUTH.authenticate(body.username, body.password, client_ip)
    if status != 200 or not token:
        raise HTTPException(status, msg)
    response.set_cookie(
        key=auth_mod.COOKIE_NAME,
        value=token,
        max_age=auth_mod.SESSION_TTL,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return {"ok": True, "username": msg}


@app.post("/api/auth/logout")
async def auth_logout(request: Request, response: Response):
    AUTH.logout(request.cookies.get(auth_mod.COOKIE_NAME))
    response.delete_cookie(key=auth_mod.COOKIE_NAME, path="/")
    return {"ok": True}


class ModeBody(BaseModel):
    mode: Literal["rule", "global", "direct"]


class ConfigPatch(BaseModel):
    system_proxy: bool | None = None
    allow_lan: bool | None = None
    tun_enable: bool | None = None


class SelectBody(BaseModel):
    group: str = Field(min_length=1, max_length=256)
    node: str = Field(min_length=1, max_length=512)


class DelayBody(BaseModel):
    name: str = Field(min_length=1, max_length=512)
    url: str = "https://www.gstatic.com/generate_204"
    timeout: int = Field(5000, ge=100, le=15000)


class GroupDelayBody(BaseModel):
    group: str = Field(min_length=1, max_length=256)
    url: str = "https://www.gstatic.com/generate_204"
    timeout: int = Field(5000, ge=100, le=15000)


class ProfileCreate(BaseModel):
    name: str = Field(default="", max_length=120)
    url: str | None = Field(default=None, max_length=4096)
    text: str | None = Field(default=None, max_length=3_000_000)
    interval: float | None = Field(default=None, ge=0, le=720)
    age_key: str | None = Field(default=None, max_length=256)
    overrides: list[str] | None = Field(default=None, max_length=1024)


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    url: str | None = Field(default=None, max_length=4096)
    text: str | None = Field(default=None, max_length=3_000_000)
    interval: float | None = Field(default=None, ge=0, le=720)
    age_key: str | None = Field(default=None, max_length=256)
    overrides: list[str] | None = Field(default=None, max_length=1024)


async def _fetch_proxies_and_groups() -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    version, cfg, raw = await asyncio.gather(
        broker.request("GET", "/version"),
        broker.request("GET", "/configs"),
        broker.request("GET", "/proxies"),
    )
    all_map = raw.get("proxies") or {}
    groups = []
    nodes = {}
    for name, info in all_map.items():
        if "all" in info:
            if name == "GLOBAL" and cfg.get("mode") != "global":
                continue
            groups.append({
                "name": name,
                "type": info.get("type", ""),
                "current": info.get("now") or "",
                "delay": (info.get("history") or [{}])[-1].get("delay"),
                "fixed": info.get("fixed") or "",
                "hidden": bool(info.get("hidden")),
                "nodes": info.get("all") or [],
            })
        else:
            hist = info.get("history") or []
            last = hist[-1] if hist else None
            nodes[name] = {
                "name": name,
                "type": info.get("type", ""),
                "alive": info.get("alive", True),
                "udp": bool(info.get("udp", False)),
                "delay": last.get("delay") if last else None,
                "history": hist[-1:],
            }
    return version, groups, {"config": cfg, "nodes": nodes}


# Backward-compatible endpoint for mac/network_probe.py
@app.get("/api/mihomo")
async def legacy_snapshot():
    st = await broker.engine_state()
    if not st.get("ready"):
        return {"state": "stopped", "mode": "rule", "groups": [], "nodes": {}}
    version, groups, extra = await _fetch_proxies_and_groups()
    return {
        "state": "running" if st.get("enabled") else "stopped",
        "version": version.get("version"),
        "mode": extra["config"].get("mode", "rule"),
        "port": st.get("mixed_port", 7891),
        "system_tun": bool((extra["config"].get("tun") or {}).get("enable")),
        "groups": groups,
        "nodes": extra["nodes"],
    }


@app.get("/api/overview")
async def overview():
    try:
        st = await broker.engine_state()
    except HTTPException as exc:
        return {"running": False, "error": exc.detail}
    running = bool(st.get("ready") and st.get("enabled"))
    version, cfg, groups, rules_count, nodes_count = {}, {}, [], 0, 0
    if st.get("ready"):
        version, groups, extra = await _fetch_proxies_and_groups()
        cfg = extra["config"]
        nodes_count = len(extra["nodes"])
        try:
            rules = await broker.request("GET", "/rules")
            rules_count = len(rules.get("rules") or [])
        except Exception:
            pass
    lib = {"items": []} if portable.controller else profiles.list_profiles()
    active_prof = next((p for p in lib["items"] if p["active"]), None)
    if active_prof:
        active_prof.pop("url", None)
    visible_groups = [g for g in groups if not g["hidden"] and g["name"] != "GLOBAL"]
    tun_cfg = cfg.get("tun") or {}
    tun_ip = (tun_cfg.get("inet4-address") or ["198.18.0.1/30"])[0].split("/")[0]
    proxy_enabled = st.get("system_proxy")
    if proxy_enabled is None:
        proxy_enabled = await asyncio.to_thread(system_proxy.active, st.get("mixed_port",7891))
    return {
        "running": running,
        "external": bool(portable.controller),
        "settings_supported": bool(st.get("settings_supported")),
        "controls": [k for k in ("proxy", "tun", "lan") if st.get(k + "_control", st.get("settings_supported"))],
        "engine_ready": bool(st.get("ready")),
        "version": version.get("version", ""),
        "pid": st.get("pid"),
        "uptime_sec": telemetry.mihomo_uptime_seconds(st.get("pid")) if running else 0,
        "mode": cfg.get("mode", "rule"),
        "mixed_port": st.get("mixed_port", 7891),
        "allow_lan": bool(cfg.get("allow-lan", False)),
        "tun_enabled": bool(tun_cfg.get("enable", st.get("tun", False))),
        "tun_device": tun_cfg.get("device", "utun"),
        "tun_ip": tun_ip,
        "lan_host": LAN_HOST,
        "system_proxy": bool(proxy_enabled),
        "exit": telemetry.exit_info,
        "services": telemetry.service_checks,
        "active_profile": active_prof,
        "counts": {
            "groups": len(groups),
            "visible_groups": len(visible_groups),
            "proxies": nodes_count,
            "rules": rules_count,
            "connections": len(telemetry.active_connections),
            "recent_requests": telemetry.total_requests,
        },
        "visible_groups": [
            {"name": g["name"], "current": g["current"], "type": g["type"]}
            for g in visible_groups
        ],
        "telemetry": {
            "up_bps": telemetry.up_bps,
            "down_bps": telemetry.down_bps,
            "up_peak": telemetry.up_peak,
            "down_peak": telemetry.down_peak,
            "up_total": telemetry.up_total,
            "down_total": telemetry.down_total,
            "mem_core": telemetry.mem_core,
            "mem_app": telemetry.mem_app,
            "history": list(telemetry.history),
        },
    }


@app.get("/api/telemetry")
async def get_telemetry():
    return {
        "up_bps": telemetry.up_bps,
        "down_bps": telemetry.down_bps,
        "up_peak": telemetry.up_peak,
        "down_peak": telemetry.down_peak,
        "up_total": telemetry.up_total,
        "down_total": telemetry.down_total,
        "mem_core": telemetry.mem_core,
        "mem_app": telemetry.mem_app,
        "connections": len(telemetry.active_connections),
        "recent_requests": telemetry.total_requests,
        "history": list(telemetry.history),
    }


@app.post("/api/engine/{action}")
async def engine_action(action: Literal["start", "stop", "restart"]):
    async with LOCK:
        mapped = {"start": "enable", "stop": "disable", "restart": "restart"}[action]
        await broker.engine_control(mapped)
    return {"ok": True}


@app.put("/api/mode")
async def set_mode(body: ModeBody):
    async with LOCK:
        await broker.request("PATCH", "/configs", json={"mode": body.mode})
    return {"ok": True, "mode": body.mode}


@app.patch("/api/settings")
async def patch_settings(body: ConfigPatch):
    settings = body.model_dump(exclude_none=True)
    async with LOCK:
        st = await broker.engine_state()
        if not st.get("settings_supported"):
            raise HTTPException(409, "请先升级系统守护程序")
        return await broker.request("POST", "/engine/control", timeout=80,
                                    json=dict(action="settings", revision=st["revision"], settings=settings))


@app.post("/api/probe")
async def run_probe():
    exit_info, checks = await asyncio.gather(telemetry.refresh_exit_info(), telemetry.check_services())
    return {"exit": exit_info, "services": checks}


@app.get("/api/proxies")
async def get_proxies():
    if not (await broker.engine_state()).get("ready"):
        return {"mode":"rule", "groups":[], "nodes":{}, "stopped":True}
    _, groups, extra = await _fetch_proxies_and_groups()
    return {"mode": extra["config"].get("mode", "rule"), "groups": groups, "nodes": extra["nodes"]}


@app.put("/api/proxies/select")
async def select_proxy(body: SelectBody):
    async with LOCK:
        await broker.request("PUT", f"/proxies/{quote(body.group, safe='')}", json={"name": body.node})
    return {"ok": True}


@app.post("/api/proxies/delay")
async def test_delay(body: DelayBody):
    async with DELAY_SEM:
        try:
            res = await broker.request(
                "GET",
                f"/proxies/{quote(body.name, safe='')}/delay",
                params={"url": body.url, "timeout": body.timeout},
                timeout=body.timeout / 1000 + 3,
            )
            return {"name": body.name, "delay": res.get("delay")}
        except HTTPException as exc:
            if exc.status_code == 504 or exc.status_code == 409 and "HTTP 504" in str(exc.detail):
                return {"name": body.name, "delay": None, "error": "超时"}
            raise


@app.post("/api/proxies/group-delay")
async def test_group_delay(body: GroupDelayBody, stream: bool = False):
    raw = await broker.request("GET", "/proxies")
    names = raw["proxies"].get(body.group, {}).get("all", [])
    if not names:
        raise HTTPException(404, "找不到策略组")
    async def measure(name):
        try:
            return await test_delay(DelayBody(name=name, url=body.url, timeout=body.timeout))
        except HTTPException as exc:
            return {"name": name, "delay": None, "error": str(exc.detail)}

    async def results():
        tasks = [asyncio.create_task(measure(n)) for n in names]
        try:
            for task in asyncio.as_completed(tasks):
                yield await task
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    if stream:
        async def lines():
            async for row in results():
                yield json.dumps(row) + "\n"
        return StreamingResponse(lines(), media_type="application/x-ndjson")
    rows = [row async for row in results()]
    delays = {r["name"]: r["delay"] for r in rows if r["delay"]}
    if not delays:
        raise HTTPException(502, "全部节点测速失败")
    return {"delays": delays, "total": len(rows)}


@app.get("/api/connections")
async def get_connections():
    return {
        "active": telemetry.active_connections,
        "recent": list(telemetry.recent_requests),
        "upload_total": telemetry.up_total,
        "download_total": telemetry.down_total,
        "total_requests": telemetry.total_requests,
    }


@app.delete("/api/connections")
async def close_all_connections():
    await broker.request("DELETE", "/connections")
    return {"ok": True}


@app.delete("/api/connections/{cid}")
async def close_connection(cid: str):
    await broker.request("DELETE", f"/connections/{quote(cid, safe='')}")
    return {"ok": True}


@app.get("/api/rules")
async def get_rules():
    data = await broker.request("GET", "/rules")
    return {"rules": data.get("rules") or []}


@app.get("/api/logs")
async def get_logs():
    return {"logs": list(telemetry.logs)}


class AttachedAction(BaseModel):
    action: Literal["refresh", "rules", "priority", "restore"]
    version: str = Field(pattern="^[a-f0-9]{64}$")
    text: str = Field(default="", max_length=262144)


@app.post("/api/attached")
async def manage_attached(body: AttachedAction):
    path = attached.config()
    if not portable.controller or not path:
        raise HTTPException(403, "外部配置管理未启用")
    async with LOCK:
        try:
            if profiles.external_library() and attached.selection():
                raise HTTPException(409, "请先切回系统配置")
            with attached.edit_lock(body.action):
                staged = await asyncio.to_thread(attached.prepare, body.action, body.version, body.text)
                if isinstance(staged, Path):
                    async def reload_config(source):
                        await attached.reload_core(source)
                    try:
                        await reload_config(staged)
                        attached.write(path.with_suffix(".previous"), path.read_bytes())
                        staged.replace(path)
                    except Exception:
                        try:
                            await reload_config(path)
                        except Exception:
                            raise HTTPException(503, "恢复加载失败，请检查内核") from None
                        raise HTTPException(409, "应用失败，已重新加载原配置") from None
                    finally:
                        staged.unlink(missing_ok=True)
                return {"changed": bool(staged)}
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(409, "操作失败，请检查版本、订阅或 YAML 并刷新页面") from None


@app.post("/api/profiles-tools/{action}")
async def profile_tools(action: str, body: dict):
    async with LOCK:
        return await workspace.handle(action, body)


@app.get("/api/profiles")
async def api_list_profiles():
    if profiles.external_library():
        lib = profiles.list_profiles()
        lib["system"] = os.getenv("MANTA_SYSTEM_NAME", "系统配置")
        if not lib["active"]:
            lib["managed"] = await asyncio.to_thread(attached.status)
        return lib
    if portable.controller:
        data = await broker.request("GET", "/providers/proxies")
        return {"external": True, "managed": await asyncio.to_thread(attached.status), "providers": [
            {"name": name, "count": len(row.get("proxies") or []), "updated": row.get("updatedAt")}
            for name, row in data.get("providers", {}).items()]}
    return profiles.list_profiles()


@app.get("/api/profiles/{pid}")
async def api_get_profile(pid: str):
    data = profiles.load_library()
    row = data["items"].get(pid)
    if not row:
        raise HTTPException(404, "配置不存在")
    return {**profiles.summarize_profile(pid, row, data.get("active")), "source": row.get("source", "")}


@app.get("/api/profiles/{pid}/compare")
async def api_compare(pid: str):
    return await asyncio.to_thread(profiles.compare_rules, pid)


@app.get("/api/profiles/{pid}/download")
async def api_download_profile(pid: str):
    data = profiles.load_library()
    row = data["items"].get(pid)
    if not row:
        raise HTTPException(404, "配置不存在")
    filename = f"{row.get('name') or pid}.yaml"
    return Response(
        content=profiles.effective(row["source"], row.get("overrides")),
        media_type="text/yaml; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{quote(filename)}"'},
    )


@app.post("/api/profiles")
async def api_create_profile(body: ProfileCreate):
    async with LOCK:
        return await profiles.create_profile(body.name, body.url, body.text, body.interval, body.overrides, body.age_key)


@app.put("/api/profiles/{pid}")
async def api_update_profile(pid: str, body: ProfileUpdate):
    async with LOCK:
        return await profiles.update_profile(pid, body.name, body.url, body.text, body.interval, body.overrides, body.age_key)


@app.post("/api/profiles/{pid}/restore/{stamp}")
async def restore_profile(pid: str, stamp: float):
    async with LOCK:
        return await profiles.restore(pid, stamp)


@app.post("/api/profiles/{pid}/activate")
async def api_activate_profile(pid: str):
    async with LOCK:
        return await profiles.activate_profile(pid)


@app.post("/api/profiles/{pid}/refresh")
async def api_refresh_profile(pid: str):
    async with LOCK:
        return await profiles.refresh_profile(pid)


@app.post("/api/profiles/refresh-all")
async def api_refresh_all():
    lib = profiles.load_library()
    results = []
    for pid, row in list(lib["items"].items()):
        if row.get("url"):
            try:
                async with LOCK:
                    r = await profiles.refresh_profile(pid)
                results.append({"id": pid, "ok": True, "changed": r["changed"]})
            except HTTPException as exc:
                results.append({"id": pid, "ok": False, "error": exc.detail})
    return {"results": results}


@app.delete("/api/profiles/{pid}")
async def api_delete_profile(pid: str):
    async with LOCK:
        return await profiles.delete_profile(pid)


@app.get("/{path:path}")
async def spa(path: str):
    target = (STATIC_DIR / path).resolve()
    if path and target.is_file() and STATIC_DIR.resolve() in target.parents:
        return FileResponse(target, headers={"Cache-Control": "no-cache"})
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


def _bind_sockets(hosts: list[str], port: int) -> list[socket.socket]:
    socks = []
    for h in hosts:
        h = h.strip()
        if not h:
            continue
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE if os.name == "nt" else socket.SO_REUSEADDR, 1)
        try:
            s.bind((h, port))
            s.listen(128)
            s.set_inheritable(False)
            socks.append(s)
        except OSError:
            s.close()
    if len(socks) != len([h for h in hosts if h.strip()]):
        for sock in socks: sock.close()
        raise RuntimeError("等待监听地址就绪")

    return socks


def main() -> None:
    port = PORT
    hosts = os.getenv("MIHOMO_WEB_HOSTS", "127.0.0.1").split(",")
    socks = _bind_sockets(hosts, port)
    config = uvicorn.Config(app, proxy_headers=False, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    asyncio.run(server.serve(sockets=socks))


if __name__ == "__main__":
    main()
