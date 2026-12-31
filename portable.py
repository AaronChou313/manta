"""User-level service. Keep system launchd installations on the socket backend."""
import argparse
import asyncio
import getpass
import ipaddress
import os
from pathlib import Path
import shutil
import socket
import sys

import httpx
from fastapi import HTTPException

engine = None
controller = None
headers = {}
mixed_port = 7890


def _detect_lan_ip() -> str:
    fake_ip = ipaddress.ip_network("198.18.0.0/15")
    for target in ("192.168.0.1", "10.0.0.1", "192.0.2.1"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((target, 80))
                ip = s.getsockname()[0]
                addr = ipaddress.ip_address(ip)
                if not addr.is_loopback and addr not in fake_ip:
                    return ip
        except OSError:
            pass
    return "127.0.0.1"


def main():
    global engine, controller, mixed_port
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group()
    group.add_argument('--binary', help='Path to a trusted Mihomo executable')
    group.add_argument('--install-core', action='store_true',
                       help='Download a verified private Mihomo binary and start Manta')
    group.add_argument('--attach', type=int, metavar='PORT', help='Connect to an existing loopback controller')
    p.add_argument('--secret-file', type=Path)
    p.add_argument('--port', type=int, default=9787)
    p.add_argument('--mixed-port', type=int, default=7890)
    p.add_argument('--controller-port', type=int, default=19090)
    p.add_argument('--state', type=Path, default=Path.home()/'.config/mihomo-web/portable')
    p.add_argument('--desktop-proxy', action='store_true', help='Enable user desktop proxy controls')
    p.add_argument('--manage-tun', action='store_true', help='Allow TUN controls for a capable core (initially off)')
    p.add_argument('--auth', action='store_true', help='Require login with credentials configured via --set-auth')
    p.add_argument('--lan-web', action='store_true',
                   help='Allow private LAN browsers to access the web UI (implies and enforces --auth)')
    p.add_argument('--lan-proxy', default='', metavar='CIDR[,CIDR...]',
                   help='Allow LAN proxy sharing on mixed-port for listed private CIDRs')
    p.add_argument('--lan-host', default='', help='Display LAN IP/host in dashboard LAN sharing card')
    p.add_argument('--set-auth', nargs='?', const='', metavar='USERNAME',
                   help='Configure or update login credentials in <state>/auth.json and exit')
    login = p.add_mutually_exclusive_group()
    login.add_argument('--install-login', action='store_true', help='Register a per-user login service')
    login.add_argument('--remove-login', action='store_true', help='Remove the per-user login service')
    args = p.parse_args()
    home = args.state.expanduser().resolve()

    if __package__:
        from . import auth as auth_mod
    else:
        import auth as auth_mod

    if args.set_auth is not None:
        if sys.stdin.isatty():
            user = args.set_auth.strip() or input('Username [admin]: ').strip() or 'admin'
            pw1 = getpass.getpass('Password: ')
            pw2 = getpass.getpass('Confirm password: ')
            if pw1 != pw2:
                p.error('Passwords do not match')
            pw = pw1
        else:
            lines = sys.stdin.read().splitlines()
            if args.set_auth.strip():
                user = args.set_auth.strip()
                pw = lines[0] if lines else ''
            elif len(lines) >= 2:
                user, pw = lines[0].strip(), lines[1]
            else:
                p.error('Non-interactive --set-auth requires username and password on stdin')
        try:
            target = auth_mod.set_credentials(home, user, pw)
        except ValueError as exc:
            p.error(str(exc))
        print(f'Saved login credentials for {user} in {target}', flush=True)
        return

    if args.attach and (args.desktop_proxy or args.manage_tun or args.lan_proxy):
        p.error('Network switches require managed mode')
    if args.install_core and args.remove_login:
        p.error('--install-core conflicts with --remove-login')
    if args.install_login or args.remove_login:
        if not __package__:
            p.error('Install the package first, then use manta --install-login')
        from .login_service import register
        if args.remove_login:
            return register([], remove=True)

    auth_enabled = bool(args.auth or args.lan_web)
    if auth_enabled and not auth_mod.load_credentials(home):
        p.error('Login credentials not configured. Run `manta --set-auth` first.')

    lan_cidrs = []
    if args.lan_proxy:
        try:
            for item in args.lan_proxy.split(','):
                item = item.strip()
                if not item:
                    continue
                net = ipaddress.ip_network(item, strict=False)
                if not net.is_private:
                    raise ValueError(f'non-private CIDR: {item}')
                lan_cidrs.append(str(net))
        except ValueError as exc:
            p.error(f'Invalid --lan-proxy CIDR: {exc}')

    ports = [args.port, args.attach] if args.attach is not None else [args.port, args.mixed_port, args.controller_port]
    if len(set(ports)) != len(ports) or not all(0 < port < 65536 for port in ports):
        p.error('Choose distinct ports between 1 and 65535')
    if args.secret_file and not args.attach:
        p.error('--secret-file requires --attach')
    if not args.attach:
        if __package__:
            from . import core_install
        else:
            import core_install
        private = core_install.private_binary(home)
        if args.install_core:
            try:
                private = core_install.install(home)
            except (OSError, ValueError) as exc:
                p.error(f'Mihomo installation failed: {exc}')
            print(f'Installed Mihomo {core_install.VERSION} in {private}', flush=True)
        binary = shutil.which(args.binary or (str(private) if private.is_file() else 'mihomo'))
        if not binary:
            p.error('Mihomo not found. Use --install-core, --binary PATH or --attach PORT')
    if args.install_login:
        options = ['--port', str(args.port), '--state', str(home)]
        if args.attach:
            options.extend(['--attach', str(args.attach)])
            if args.secret_file:
                options.extend(['--secret-file', str(args.secret_file.resolve(strict=True))])
        else:
            options.extend(['--binary', str(Path(binary).resolve()), '--mixed-port', str(args.mixed_port),
                            '--controller-port', str(args.controller_port)])
        if args.desktop_proxy:
            options.append('--desktop-proxy')
        if args.manage_tun:
            options.append('--manage-tun')
        if args.auth:
            options.append('--auth')
        if args.lan_web:
            options.append('--lan-web')
        if lan_cidrs:
            options.extend(['--lan-proxy', ','.join(lan_cidrs)])
        if args.lan_host:
            options.extend(['--lan-host', args.lan_host])
        return register(options)

    lan_host = args.lan_host.strip() or (_detect_lan_ip() if (args.lan_web or lan_cidrs) else '127.0.0.1')
    os.environ.update(
        MIHOMO_WEB_STATE=str(home),
        MIHOMO_WEB_PORT=str(args.port),
        MIHOMO_WEB_HOSTS='0.0.0.0' if args.lan_web else '127.0.0.1',
        MIHOMO_WEB_LAN_HOST=lan_host,
        MIHOMO_WEB_AUTH='1' if auth_enabled else '0',
        MIHOMO_WEB_LAN_WEB='1' if args.lan_web else '0',
    )
    if args.attach:
        # Never use a caller-supplied remote host or follow redirects with credentials.
        controller = f'http://127.0.0.1:{args.attach}'
        if args.secret_file:
            headers['Authorization'] = 'Bearer ' + args.secret_file.read_text(encoding='utf-8').strip()
        mixed_port = 0
    else:
        mixed_port = args.mixed_port
        if __package__:
            from . import daemon
        else:
            import daemon
        engine = daemon.Engine(home/'engine', Path(binary).resolve(), False, mixed_port, args.controller_port,
                               desktop=args.desktop_proxy, tun_control=args.manage_tun, lan_cidrs=lan_cidrs)
    try:
        if __package__:
            from . import server
        else:
            import server
        display = f'http://{lan_host}:{args.port}' if args.lan_web else f'http://127.0.0.1:{args.port}'
        print(f'Manta: {display}' + (' (auth enabled)' if auth_enabled else ''), flush=True)
        server.main()
    finally:
        if engine:
            try:
                if 'proxy_backup' in engine.state:
                    daemon.system_proxy.desktop_toggle(engine.state, False, engine.mixed_port)
                    engine.write_config()
            finally:
                engine.stop()


async def request(method, path, timeout, **kwargs):
    global mixed_port
    if engine:
        if __package__:
            from . import daemon
        else:
            import daemon
        if kwargs.get('params'):
            path += '?' + str(httpx.QueryParams(kwargs['params']))
        try:
            return await asyncio.to_thread(daemon.dispatch, engine, method, path, kwargs.get('json'))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
    if path == '/engine/state':
        cfg = await request('GET', '/configs', timeout)
        mixed_port = cfg.get('mixed-port') or cfg.get('port') or 0
        return dict(ready=True, enabled=True, mixed_port=mixed_port, system_proxy=False, revision='external')
    if path.startswith('/engine/'):
        raise HTTPException(409, '请在原服务中管理内核与配置')
    async with httpx.AsyncClient(base_url=controller, headers=headers, timeout=timeout, trust_env=False) as client:
        response = await client.request(method, path, **kwargs)
    if not response.is_success:
        raise HTTPException(response.status_code, '控制器认证失败，请检查密钥' if response.status_code == 401
                            else f'内核拒绝操作，HTTP {response.status_code}')
    return response.json() if response.content else {}
