import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

import httpx
from test_mihomo import free_port


@unittest.skipUnless(shutil.which('mihomo'), 'requires mihomo on PATH')
class PortableTests(unittest.TestCase):
    def start(self, *options):
        port = free_port()
        proc = subprocess.Popen([sys.executable, 'run.py', '--port', str(port), *options])
        def stop():
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=15)
        self.addCleanup(stop)
        client = httpx.Client(base_url=f'http://127.0.0.1:{port}/api/', trust_env=False,
                              headers={'X-Mihomo-Web':'mihomo'}, timeout=20)
        self.addCleanup(client.close)
        for _ in range(100):
            self.assertIsNone(proc.poll())
            try:
                client.get('telemetry').raise_for_status()
                return client
            except httpx.ConnectError:
                time.sleep(.1)
        self.fail('service startup timed out')

    def test_managed_and_attached(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        control = str(free_port())
        web = self.start('--state',tmp.name,'--mixed-port',str(free_port()),'--controller-port',control)
        self.assertFalse(web.get('overview').json()['running'])
        row = web.post("profiles", json={"name":"测试","text":"rules: ['MATCH,DIRECT']"}).raise_for_status().json()
        web.post('profiles/'+row['id']+'/activate').raise_for_status()
        web.post('engine/start').raise_for_status()
        self.addCleanup(lambda: web.post('engine/stop'))
        restart = web.post('engine/restart')
        self.assertEqual(restart.status_code, 200, restart.text)
        self.assertTrue(web.get('overview').json()['running'])
        key = Path(tmp.name)/'key'
        key.write_text(json.loads((key.parent/'engine/secret.json').read_text()))
        other = self.start('--attach',control,'--secret-file',str(key),'--state',tmp.name)
        self.assertTrue(other.get('overview').json()['external'])
        self.assertIn('providers',other.get('profiles').json())
        self.assertEqual(other.post('profiles',json={}).status_code,403)
        self.assertEqual(other.post('engine/stop').status_code,409)
        other.put('mode',json={'mode':'direct'}).raise_for_status()
        self.assertEqual(web.get('overview').json()['mode'],'direct')
        web.post('engine/stop').raise_for_status()


class AttachedTests(unittest.IsolatedAsyncioTestCase):
    async def test_edit_restore_and_failure(self):
        from unittest.mock import patch, AsyncMock
        import os
        import server
        import attached
        from fastapi import HTTPException

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.yaml"
            path.write_text("rules: ['MATCH,DIRECT']\nsecret: example\n")
            original = path.read_bytes()
            with patch.dict(os.environ, MANTA_CONFIG=str(path)), \
                    patch.object(server.portable, "controller", "local"), \
                    patch.object(server.broker, "request", new_callable=AsyncMock) as reload, \
                    patch.object(attached.subprocess, "run") as validate:
                def action(name):
                    return server.AttachedAction(action=name, version=attached.status()["version"],
                                                 text='- "MATCH,REJECT"')
                self.assertNotIn("example", str(attached.status()))
                edit = action("rules")
                await server.manage_attached(edit)
                self.assertIn(b"MATCH,REJECT", path.read_bytes())
                with self.assertRaises(HTTPException):
                    await server.manage_attached(edit)
                await server.manage_attached(action("restore"))
                self.assertEqual(original, path.read_bytes())
                reload.reset_mock()
                reload.side_effect = [RuntimeError(), {}]
                with self.assertRaises(HTTPException):
                    await server.manage_attached(edit)
                self.assertEqual(reload.await_count, 2)
                self.assertEqual(original, path.read_bytes())
                validate.side_effect = RuntimeError()
                with self.assertRaises(HTTPException):
                    await server.manage_attached(edit)
                self.assertFalse(path.with_suffix(".manta.yaml").exists())
                self.assertEqual(original, path.read_bytes())

    async def test_disabled(self):
        import server
        from fastapi import HTTPException
        from unittest.mock import patch
        with patch.object(server.attached, "config", return_value=None):
            with self.assertRaises(HTTPException) as error:
                await server.manage_attached(server.AttachedAction(action="refresh", version="0"*64))
            self.assertEqual(error.exception.status_code, 403)

    async def test_compatible_entry_points(self):
        import tomllib
        scripts = tomllib.loads(Path(__file__).with_name("pyproject.toml").read_text(
            encoding="utf-8"))["project"]["scripts"]
        self.assertEqual(scripts["manta"], scripts["mihomo-web"])


class InstallerTests(unittest.TestCase):
    def test_install_and_reject_corruption(self):
        import gzip
        import hashlib
        import io
        import zipfile
        from unittest.mock import patch
        import core_install as core

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("mihomo.exe", b"example")
        for system, machine, data in [("Windows", "AMD64", buf.getvalue()),
                                      ("Darwin", "arm64", gzip.compress(b"example")),
                                      ("Linux", "aarch64", gzip.compress(b"example"))]:
            with self.subTest(system=system), tempfile.TemporaryDirectory() as tmp, \
                    patch.object(core.platform, "system", return_value=system), \
                    patch.object(core.platform, "machine", return_value=machine), \
                    patch.object(core.urllib.request, "urlopen") as fetch, \
                    patch.dict(core.DIGESTS, dict.fromkeys(core.DIGESTS, hashlib.sha256(data).hexdigest())):
                fetch.side_effect = [io.BytesIO(data), io.BytesIO(b"invalid")]
                binary = core.install(Path(tmp))
                self.assertEqual(binary.read_bytes(), b"example")
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    core.install(Path(tmp))
                self.assertEqual(binary.read_bytes(), b"example")


class LibraryTests(unittest.IsolatedAsyncioTestCase):
    async def test_restore_overrides_and_limit(self):
        from unittest.mock import patch, AsyncMock
        import profiles
        import yaml
        with tempfile.TemporaryDirectory() as d, patch.object(profiles, 'LIBRARY_PATH', Path(d)/'library'), \
                patch.object(profiles, 'validate_and_apply', new_callable=AsyncMock) as check:
            p = await profiles.create_profile('test', 'https://example.org', 'rules: [DIRECT]', 6, ['MATCH,DIRECT'])
            pid = p['id']
            await profiles.activate_profile(pid)
            for i in range(7):
                await profiles.update_profile(pid, None, None, f'rules: [rule{i}]')
            with patch.object(profiles, 'download_subscription', return_value=('rules: [remote]', {})):
                await profiles.refresh_profile(pid)
            self.assertEqual(yaml.safe_load(check.await_args.args[0])['rules'], ['MATCH,DIRECT', 'remote'])
            versions = profiles.list_profiles()['items'][0]['history']
            self.assertEqual(len(versions), 5)
            await profiles.restore(pid, versions[0])
            row = profiles.load_library()['items'][pid]
            self.assertEqual(row['source'], 'rules: [rule6]')
            self.assertEqual(row['interval'], 0)
            check.side_effect = ValueError()
            with self.assertRaises(ValueError):
                await profiles.update_profile(pid, None, None, 'rules: [rejected]')
            self.assertEqual(row, profiles.load_library()['items'][pid])


class PriorityTests(unittest.TestCase):
    def test_preserve_separate_priority_rules(self):
        import os
        from unittest.mock import patch
        import attached
        import yaml
        with tempfile.TemporaryDirectory() as d, patch.object(attached.subprocess, 'run'):
            path = Path(d)/'config.yaml'
            path.write_text("rules: ['MATCH,DIRECT']\n")
            with patch.dict(os.environ, MANTA_CONFIG=str(path), MANTA_PRIORITY="1"):
                for action, text in [('priority', '["DOMAIN,example.org,DIRECT"]'),
                                     ('rules', '["MATCH,REJECT"]')]:
                    staged = attached.prepare(action, attached.status()['version'], text)
                    staged.replace(path)
                self.assertEqual(yaml.safe_load(path.read_bytes())['rules'],
                                 ['DOMAIN,example.org,DIRECT', 'MATCH,REJECT'])
                self.assertEqual(attached.status()['rules'], ['MATCH,REJECT'])
                staged = attached.prepare('priority', attached.status()['version'], '[]')
                self.assertEqual(yaml.safe_load(staged.read_bytes())['rules'], ['MATCH,REJECT'])


class ExternalLibraryTests(unittest.IsolatedAsyncioTestCase):
    async def test_switch_update_restore(self):
        import os
        import yaml
        import attached
        import portable
        import profiles
        from fastapi import HTTPException
        from unittest.mock import patch, AsyncMock
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"config.yaml"
            base = b"rules: [\"DOMAIN,mesh.example,DIRECT\", \"MATCH,DIRECT\"]\nmixed-port: 12345\n"
            path.write_bytes(base)
            with patch.dict(os.environ, MANTA_LIBRARY="1", MANTA_CONFIG=str(path), MANTA_KEEP_DIRECT="1"), \
                    patch.object(portable, "controller", "test"), \
                    patch.object(profiles, "LIBRARY_PATH", Path(tmp)/"library"), \
                    patch.object(attached.subprocess, "run"), \
                    patch.object(attached, "reload_core", new_callable=AsyncMock) as reload:
                a = await profiles.create_profile("A", None, "rules: ['MATCH,REJECT']\nmixed-port: 1")
                b = await profiles.create_profile("B", None, "rules: ['MATCH,DIRECT']")
                self.assertEqual(path.read_bytes(), base)
                self.assertNotIn("url", profiles.list_profiles()["items"][0])
                await profiles.activate_profile(a["id"])
                current = yaml.safe_load(path.read_bytes())
                self.assertEqual(current["mixed-port"], 12345)
                self.assertEqual(current["rules"], ["DOMAIN,mesh.example,DIRECT", "MATCH,REJECT"])
                self.assertTrue(profiles.compare_rules(b["id"])["diff"])
                with self.assertRaises(HTTPException):
                    await profiles.delete_profile(a["id"])
                reload.side_effect = [ValueError(), None]
                with self.assertRaises(HTTPException):
                    await profiles.activate_profile(b["id"])
                self.assertEqual(attached.selection(), a["id"])
                reload.side_effect = None
                await profiles.activate_profile(b["id"])
                await profiles.activate_profile("system")
                self.assertEqual(path.read_bytes(), base)
                self.assertIsNone(profiles.list_profiles()["active"])
