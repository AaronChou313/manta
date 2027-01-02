import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
import pyrage
import yaml
from fastapi import HTTPException
import profiles
import workspace


class WorkspaceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(profiles, 'LIBRARY_PATH', self.home/'lib'))
        self.enterContext(patch.object(profiles, 'STATE_DIR', self.home))
        self.enterContext(patch.object(profiles, 'validate_and_apply'))

    def test_age(self):
        key = pyrage.x25519.Identity.generate()
        for armor in [False, True]:
            raw = pyrage.encrypt(b'example', [key.to_public()], armored=armor)
            response = httpx.Response(200, content=raw)
            self.assertEqual(profiles.decode_subscription(response, str(key)), 'example')
            with self.assertRaises(HTTPException):
                profiles.decode_subscription(response, '')

    async def test_webdav(self):
        from unittest.mock import AsyncMock
        await profiles.create_profile('fixture', None, 'rules: [DIRECT]')
        body = dict(password='local test fixture', url='https://example.org/file')
        with patch.object(workspace.httpx, 'AsyncClient') as cls:
            client = cls.return_value.__aenter__.return_value
            client.put = AsyncMock(return_value=httpx.Response(201, request=httpx.Request('PUT',body['url'])))
            await workspace.handle('push', body)
            blob = client.put.call_args.kwargs['content']
            self.assertNotIn(b'fixture',blob)
            profiles.LIBRARY_PATH.unlink()
            client.get = AsyncMock(return_value=httpx.Response(200, content=blob, request=httpx.Request('GET',body['url'])))
            self.assertEqual((await workspace.handle('pull',body))['count'],1)
            self.assertEqual((await workspace.handle('pull',body))['count'],0)

    async def test_preview(self):
        p = await profiles.create_profile('test','https://example.org','rules: [original]')
        with patch.object(profiles,'download_subscription',return_value=('rules: [updated]',{})) as fetch:
            self.assertTrue((await workspace.handle('preview', p))['lines'])
            self.assertEqual(profiles.load_library()['items'][p['id']]['source'],'rules: [original]')
            await workspace.handle('accept',p)
            self.assertEqual(fetch.await_count,1)
        await workspace.handle('global',{'rules':['first']})
        self.assertEqual(yaml.safe_load(profiles.effective('rules: [updated]', ['second']))['rules'],
                         ['first','second','updated'])

    async def test_chain(self):
        doc = {'proxies':[{'name':'B','dialer-proxy':'A'}], 'proxy-groups':[{'name':'G','proxies':['B']}]}
        self.assertEqual((await workspace.handle('parse',await workspace.handle('yaml',{'doc':doc})))['doc'],doc)
