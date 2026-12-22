"""Real loopback sockets. The two Host values simulate the trusted TLS reverse proxy."""
import asyncio
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.parse import urlsplit, parse_qs

from thoughtflow.app import ROOT

ORIGIN = 'https://192.0.2.20:8443'
RESOURCE = ORIGIN + '/mcp'
CALLBACK = 'https://chatgpt.com/connector/oauth/test-callback'
REMOTE = {'Host':urlsplit(ORIGIN).netloc}
STAGE = dict(title='轨迹', conversation_key='sim', segment_key='s1', questions=[{'text':'速度？'}])


@unittest.skipUnless(importlib.util.find_spec('mcp'), 'Remote MCP requires requirements-optional.txt')
class Remote(unittest.TestCase):
    def setUp(self):
        import httpx
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.start()
        self.addCleanup(self.stop)
        self.web = httpx.Client(base_url=self.local, trust_env=False,
            headers={'X-ThoughtFlow':'local', 'Origin':ORIGIN})
        self.addCleanup(self.web.close)
        self.http = httpx.Client(base_url=self.local, trust_env=False, headers=REMOTE)
        self.addCleanup(self.http.close)

    def start(self):
        import httpx
        env = {k:v for k,v in os.environ.items() if not k.startswith('THOUGHTFLOW_')}
        env.update(THOUGHTFLOW_PUBLIC_ORIGIN=ORIGIN, PYTHONUTF8='1')
        log = self.root/'startup'
        with log.open('wb') as stream:
            self.process = subprocess.Popen([sys.executable,'-m','thoughtflow','--root',self.root/'data',
                'serve','--no-browser','--port','0'], cwd=ROOT, env=env, stdout=stream)
        for _ in range(300):
            lines = log.read_text(encoding='utf-8').splitlines()
            if self.process.poll() is not None:
                break
            if lines and lines[-1].startswith('http://127.0.0.1:'):
                self.local = lines[-1].rstrip('/')
                try:
                    if httpx.get(self.local+'/health', trust_env=False).status_code == 200:
                        return
                except httpx.TransportError:
                    pass
            time.sleep(.05)
        self.stop()
        self.fail('Remote server failed to start')

    def stop(self):
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=12)

    def ui(self, route, **data):
        response = self.web.post('/v2/'+route, json=data)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def new(self, name='demo', **extra):
        return self.ui('client', **dict(dict(name=name, mode='C', readable=True, remote=True), **extra))

    def status(self, token):
        return self.http.post('/mcp', headers={'Authorization':'Bearer '+token}, json={
            'jsonrpc':'2.0','id':1,'method':'ping'}).status_code

    def test_isolation(self):
        self.assertEqual(self.ui('board')['mcp_url'], RESOURCE)
        self.assertEqual(self.web.get('/').status_code, 200)
        self.assertEqual(self.web.post('/v2/board',json={},headers={'Origin':'https://invalid.test'}).status_code,403)
        self.assertEqual(self.web.post('/v2/client',json={'name':'x','mode':'D','remote':True}).status_code,400)
        self.assertEqual(self.ui('board')['clients'], [])
        self.assertEqual(self.http.post('/v2/board',json={}).status_code,404)
        self.assertEqual(self.http.get('/').status_code,404)
        self.assertEqual(self.http.get('/mcp',headers={'Host':'unknown.test'}).status_code,403)
        self.assertEqual(self.http.get('/mcp',headers={'Origin':'null'}).status_code,403)
        self.assertEqual(self.http.post('/mcp?token=secret',json={}).status_code,400)
        self.assertEqual(self.status(self.new(remote=False)['token']),401)
        denied = self.http.get('/mcp')
        self.assertEqual(denied.status_code,401)
        self.assertIn(ORIGIN+'/.well-known/oauth-protected-resource/mcp',denied.headers['www-authenticate'])
        resource = self.http.get('/.well-known/oauth-protected-resource/mcp').json()
        self.assertEqual(resource['resource'],RESOURCE)
        meta = self.http.get('/.well-known/oauth-authorization-server').json()
        self.assertEqual(resource['authorization_servers'],[meta['issuer']])
        self.assertEqual(meta['code_challenge_methods_supported'],['S256'])
        self.assertEqual(meta['registration_endpoint'],ORIGIN+'/register')

    def test_register_and_basic(self):
        import httpx
        for method in ['client_secret_basic','none']:
            info = self.http.post('/register',json={'redirect_uris':[CALLBACK],
                                  'token_endpoint_auth_method':method}).json()
            # A dummy code must fail at grant validation, not at client authentication.
            data = {'grant_type':'authorization_code','code':'dummy','code_verifier':'x'*48,
                    'resource':RESOURCE,'redirect_uri':CALLBACK}
            basic = None
            if method=='none':
                data['client_id']=info['client_id']
            else:
                basic = httpx.BasicAuth(info['client_id'],info['client_secret'])
            response = self.http.post('/token',data=data,auth=basic)
            self.assertEqual(response.json()['error'],'invalid_grant')
        self.assertEqual(self.http.post('/register',content=b'{',headers={
            'Content-Type':'application/json'}).status_code,400)

    def test_sdk(self):
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
        import httpx
        note = self.ui('save', title='缩放', body='合成速度记录')
        a, b = self.new(), self.new('other')
        self.ui('grant',client=a['id'],action='share',target=note['id'],rev=1)

        def payload(result):
            self.assertFalse(result.isError,result.content)
            return result.structuredContent or json.loads(result.content[0].text)

        async def session(c, authorized):
            headers = {**REMOTE,'Authorization':'Bearer '+c['token']}
            async with httpx.AsyncClient(headers=headers,trust_env=False) as client:
                async with streamable_http_client(self.local+'/mcp',http_client=client) as (rx,tx,_):
                    async with ClientSession(rx,tx) as session:
                        await session.initialize()
                        tools = (await session.list_tools()).tools
                        self.assertEqual(len(tools),6)
                        self.assertEqual([t.name for t in tools if not t.annotations.readOnlyHint],['submit_knowledge'])
                        result = await session.call_tool('get_policy',{})
                        self.assertEqual(payload(result)['mode'],'C')
                        self.assertEqual((await session.call_tool('get_knowledge',{'target':note['id']})).isError,
                                         not authorized)
                        result = await session.call_tool('get_context',{'query':'速度'})
                        self.assertEqual(len(payload(result)['items']),int(authorized))
                        result = await session.call_tool('submit_knowledge',{'stage':STAGE})
                        self.assertEqual(payload(result)['status'],'draft')
                        repeat = await session.call_tool('submit_knowledge',{'stage':STAGE})
                        self.assertTrue(payload(repeat)['duplicate'])
                        receipt = payload(result)['receipt']
                        self.assertEqual(payload(await session.call_tool('get_receipt',{'receipt':receipt}))['status'],'draft')
                        return receipt

        async def scenario():
            receipts = await asyncio.gather(session(a,True),session(b,False))
            self.assertNotEqual(*receipts)
            self.ui('save',id=note['id'],base=1,title='缩放',body='合成速度修订')
            await session(a,False)
        asyncio.run(asyncio.wait_for(scenario(),20))
        board = self.ui('board')
        self.assertEqual(len(board['drafts']),2)
        self.assertFalse(board['stages'])
        self.ui('grant',client=a['id'],action='revoke')
        self.assertEqual(self.status(a['token']),401)

    def test_oauth(self):
        import httpx
        self.http.headers['Accept']='application/json, text/event-stream'
        self.assertEqual(self.http.post('/register',json={'redirect_uris':['https://bad.test/cb']}).status_code,400)
        app = self.http.post('/register',json={'redirect_uris':[CALLBACK],'client_name':'ChatGPT',
            'token_endpoint_auth_method':'client_secret_post'}).json()
        client = self.new()
        verifier = secrets.token_urlsafe(48)
        pkce = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        auth = dict(client_id=app['client_id'],redirect_uri=CALLBACK,response_type='code',scope='thoughtflow',
                    state='123',resource=RESOURCE,code_challenge=pkce,code_challenge_method='S256')
        def begin():
            redirect = self.http.get('/authorize',params=auth)
            self.assertEqual(redirect.status_code,302,redirect.text)
            loc = redirect.headers['location'].removeprefix(ORIGIN)
            self.assertIn('OAuth',self.http.get(loc).text)
            return loc
        def consent(url, pair):
            return self.http.post(url, data={'pair':pair}, headers={'Origin':ORIGIN})
        def approve():
            loc = begin()
            pair = self.ui('grant',client=client['id'],action='pair')['code']
            self.assertEqual(self.http.post(loc,data={'pair':pair}).status_code,400)
            redirect = consent(loc,pair)
            self.assertEqual(redirect.status_code,303,redirect.text)
            self.assertEqual(consent(begin(),pair).status_code,403)
            params = parse_qs(urlsplit(redirect.headers['location']).query)
            self.assertEqual(params['state'],['123'])
            return params['code'][0]
        credentials = dict(client_id=app['client_id'],client_secret=app['client_secret'],resource=RESOURCE)
        exchange = dict(credentials, grant_type='authorization_code',redirect_uri=CALLBACK,
                        code=approve(),code_verifier=verifier)
        self.assertEqual(self.http.post('/token',data=dict(exchange,code_verifier='x'*50)).status_code,400)
        exchange['code']=approve()
        self.assertEqual(self.http.post('/token',data=dict(exchange,resource='https://bad.test')).status_code,400)
        self.assertEqual(self.http.post('/token',data=dict(exchange,client_secret='wrong')).status_code,401)
        result = self.http.post('/token',data=exchange)
        self.assertEqual(result.status_code,200,result.text)
        tokens = result.json()
        self.assertEqual(self.http.post('/token',data=exchange).status_code,400)
        self.assertEqual(self.status(tokens['access_token']),200)
        self.stop()
        self.start()
        self.web.base_url = self.http.base_url = httpx.URL(self.local)
        self.assertEqual(self.status(tokens['access_token']),200)
        renew = dict(credentials,grant_type='refresh_token',refresh_token=tokens['refresh_token'])
        fresh = self.http.post('/token',data=renew).json()
        self.assertEqual(self.http.post('/token',data=renew).status_code,400)
        self.assertEqual(self.status(tokens['access_token']),401)
        self.assertEqual(self.status(fresh['access_token']),200)
        self.ui('grant',client=client['id'],action='revoke')
        self.assertEqual(self.status(fresh['access_token']),401)
        self.assertEqual(self.status(client['token']),401)
        renew['refresh_token'] = fresh['refresh_token']
        self.assertEqual(self.http.post('/token',data=renew).status_code,400)
