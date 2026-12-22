"""Integration exercises. No production files, tokens or external endpoints."""
import base64
import concurrent.futures
import contextlib
import hashlib
import http.client
import http.server
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
from unittest import TestCase,mock
import zipfile
from thoughtflow import assistant as ai,bridge,ingest
from thoughtflow.app import Application,ROOT
from thoughtflow.store import Store,Error
from thoughtflow.server import make_server


class Case(TestCase):
    def setUp(self):
        env=mock.patch.dict(os.environ,{k:'' for k in os.environ if k.startswith('THOUGHTFLOW_')})
        env.start()
        self.addCleanup(env.stop)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.store=Store(self.path/'个人库')
        self.app=Application(self.store)
        self.stage=json.loads((ROOT/'examples/B01-case.json').read_bytes())['stages'][0]

    def do(self,op,**d):
        return self.app.call(op,d)

    def asset(self,r):
        return self.do('get',id=r['id'])['asset']

    def note(self,title='缩放',body='速度与时间缩放',**kw):
        return self.do('save',title=title,body=body,**kw)

    def drain(self):
        for _ in range(20):
            if not ai.tick(self.store):
                return
        self.fail('queue does not settle')

    def serve(self,srv):
        self.addCleanup(srv.server_close)
        t=threading.Thread(target=srv.serve_forever,kwargs={'poll_interval':0.02},daemon=True)
        t.start()
        self.addCleanup(srv.shutdown)
        return srv


class Learning(Case):
    def test_b01(self):
        r=self.do('demo')
        self.drain()
        b=self.do('board')
        self.assertEqual(2,len(b['stages']))
        self.assertEqual(1,len(self.do('query',q='初速',kind='stage',tag='轨迹规划')))
        self.assertEqual(1,len(b['edges']))
        self.assertEqual('proposed',b['edges'][0]['state'])
        self.assertEqual({},b['reviews'])
        self.assertEqual(r['note'],b['recommendation']['target'])
        self.do('feedback',action='predicted',target=r['note'],memo='均变为 3')
        self.assertEqual('实验',self.do('board')['recommendation']['action'])
        self.do('feedback',action='defer',target=r['note'])
        self.assertNotEqual(r['note'],(self.do('board')['recommendation'] or {}).get('target'))
        self.do('feedback',action='resume',target=r['note'])
        self.assertEqual(3,len(self.do('timeline')))
        self.assertFalse(self.do('query',kind='run'))
        self.assertRaises(Error,self.do,'demo')
        self.assertGreater(self.store.verify()['references'],1)

    def test_evidence(self):
        n=self.note(body='第一行\n只在固定曲线时成立。')
        self.assertRaises(Error,self.do,'card',target=n['id'],rev=1,quote='编造',title='测试',conclusion='内容')
        c=self.do('card',target=n['id'],rev=1,quote='固定曲线',title='结论',conclusion='速度减半',condition='两倍时长')
        self.note(id=n['id'],base=1,body='另一份内容')
        self.assertEqual('第 2 行',c['refs'][0]['locator'])
        md=self.do('evidence',id=c['id'],rev=1)['markdown']
        self.assertIn('已有新版本',md)
        self.assertIn('固定曲线',md)
        self.assertIn('两倍时长',md)
        self.assertNotIn(str(self.path),md)
        self.assertEqual([],self.do('query',q='固定曲线',kind='note'))
        self.assertIn('固定曲线',self.do('get',id=n['id'],rev=1)['asset']['body'])
        self.assertEqual(1,self.store.verify()['references'])

    def test_stage_document(self):
        r=self.do('stage',**self.stage)
        c=self.do('card',title='复习',conclusion='条件至关重要',target=r['id'],rev=1,quote='变成原来的一半')
        doc=self.do('evidence',id=c['id'],rev=1)['markdown']
        for phrase in ('demo-motion','合成对话 1','链式法则','时长为正','SHA-256'):
            self.assertIn(phrase,doc)

    def test_graph(self):
        n=self.do('demo')
        self.drain()
        edge=lambda:self.do('board')['edges'][0]
        def decide(action,base):
            return self.do('decide',items=[dict(id=edge()['id'],base=base,action=action)])
        decide('confirmed',1)
        self.assertEqual('confirmed',edge()['state'])
        self.assertRaises(Error,decide,'undo',1)
        decide('undo',2)
        self.assertEqual('proposed',edge()['state'])
        self.note(id=n['note'],base=1,body='时间缩放和速度连续的新版本')
        self.assertTrue(edge()['stale'])
        self.assertRaises(Error,decide,'confirmed',3)
        self.do('analyze',id=n['note'],rev=2)
        self.drain()
        self.assertFalse(edge()['stale'])
        self.assertEqual(2,edge()['refs'][0]['rev'])
        decide('rejected',4)
        self.do('analyze',id=n['note'],rev=2)
        self.drain()
        self.assertEqual('rejected',edge()['state'])
        self.assertFalse(self.do('board')['reviews'])
        self.store.verify()

    def test_contexts(self):
        r=self.note()
        a=self.do('concept',name='速度',target=r['id'])
        b=self.do('concept',name='速度',target=self.note('项目管理')['id'])
        self.assertRaises(Error,self.do,'concept',name='速度',target=r['id'])
        self.do('feedback',action='rate',target=a['id'],ratings={'variables':'unsure','derivation':None})
        self.assertNotIn(b['id'],self.do('board')['reviews'])
        self.assertEqual(r['id'],self.do('board')['recommendation']['target'])
        g=self.do('goal',title='鉴别适用域',target=r['id'])
        self.do('goal',state='paused',id=g['id'],base=1)
        self.assertEqual('paused',self.asset(g)['state'])

    def test_experiment(self):
        note=self.note()
        b=json.loads((ROOT/'examples/B01.ipynb').read_bytes())
        c=next(c for c in b['cells'] if c['cell_type']=='code')
        self.do('save',id=note['id'],base=1,title='缩放',book=b)
        d=dict(target=note['id'],rev=2,cell=c['id'],environment='Python',params='2,3',observation='合成测试')
        self.assertRaises(Error,self.do,'run',**d)
        r=self.do('run',**d,confirmed=True)
        self.assertEqual(2,r['refs'][0]['rev'])
        self.assertEqual(0,r['output_count'])
        self.assertRaises(Error,self.note,id=note['id'],base=2)
        c['metadata']['thoughtflow_output_stale']=True
        self.do('save',id=note['id'],base=2,title='缩放',book=b)
        self.assertRaises(Error,self.do,'run',**dict(d,rev=3),confirmed=True)
        card=self.do('card',title='观察',target=r['id'],rev=1,quote='合成测试',conclusion='待验证')
        self.assertIn(r['code_digest'],self.do('evidence',id=card['id'],rev=1)['markdown'])
        self.store.verify()

    def test_portable(self):
        self.do('demo')
        self.drain()
        expected=self.store.verify()
        out=self.path/'迁移库'
        shutil.copytree(self.store.vault,out/'vault')
        dest=Store(out,create=False)
        self.assertEqual(expected,dest.verify())
        self.assertEqual(1,len(Application(dest).call('board',{})['edges']))
        self.assertEqual([],Application(dest).call('board',{})['clients'])
        (out/'runtime/index.sqlite').unlink()
        dest=Store(out,create=False)
        self.assertEqual(expected,dest.verify())
        self.assertTrue(Application(dest).call('query',{'q':'速度连续'}))

    def test_damage(self):
        n=self.note()
        path=next(self.store.vault.rglob('*.md'))
        path.write_bytes(b'unexpected')
        self.assertRaises(Error,self.store.verify)
        self.assertRaises(Error,self.note,id=n['id'],base=1)
        self.assertEqual(b'unexpected',path.read_bytes())
        self.assertRaises(Error,Store,ROOT/'private')

    def test_conflict(self):
        n=self.note()
        def worker(i):
            try:
                self.note(id=n['id'],base=1,body=str(i))
                return 1
            except Error as e:
                self.assertEqual(409,e.status)
                return 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            self.assertEqual(1,sum(pool.map(worker,range(5))))
        self.assertEqual(2,self.store.verify()['revisions'])

    def test_original(self):
        p=self.path/'原件.py'
        p.write_bytes(b'print("graph")')
        def register():
            parsed=ingest.prepare(p.name,p.read_bytes())
            with self.store.tx() as s:
                return ingest.register(s,p.name,parsed,['实验'],p)
        a=register()
        self.assertEqual(b'print("graph")',p.read_bytes())
        self.assertEqual(1,register()['rev'])
        self.assertEqual('第 1 行',self.do('query',q='graph',tag='实验')[0]['locator'])
        p.write_bytes(b'print("new")')
        b=register()
        self.assertEqual((a['id'],2),(b['id'],b['rev']))
        self.do('retag',id=b['id'],base=2,tags=['新标签'])
        self.assertEqual(1,len(self.do('query',tag='新标签')))
        self.assertFalse(any(str(p).encode() in f.read_bytes() for f in self.store.vault.rglob('*') if f.is_file()))

    def test_office(self):
        for suffix,part,xml in [('docx','word/document.xml','<p><t>hello</t></p>'),
                                ('pptx','ppt/slides/slide3.xml','<p><t>hello</t></p>'),
                                ('xlsx','xl/worksheets/sheet1.xml','<c r="A1"><v>hello</v></c>')]:
            b=io.BytesIO()
            with zipfile.ZipFile(b,'w') as z:
                z.writestr(part,'<root>'+xml+'</root>')
            a=self.do('upload',name='test.'+suffix,data=base64.b64encode(b.getvalue()).decode())
            self.assertEqual('hello',self.asset(a)['body'])
        self.assertEqual(3,len(self.do('query',q='hello')))
        self.assertRaises(Error,ingest.prepare,'../not.allowed',b'bad')



class Access(Case):
    def test_mcp_requires_token(self):
        for token in (None,'','invalid-client-token'):
            with self.subTest(token=token),self.assertRaises(Error) as caught:
                bridge.call(self.store,token,'get_policy',{})
            self.assertEqual(403,caught.exception.status)

    def test_grants(self):
        c=self.do('client',name='甲',mode='D',readable=True)
        other=self.do('client',name='乙',mode='D',readable=True)
        def invoke(name,client=c,**d):
            return bridge.call(self.store,client['token'],name,d)
        n=self.note()
        self.assertFalse(invoke('search_knowledge',query='速度'))
        self.do('grant',client=c['id'],action='share',target=n['id'],rev=1)
        self.assertEqual('缩放',invoke('get_knowledge',target=n['id'])['title'])
        self.assertFalse(invoke('get_context',other,query='速度')['items'])
        self.assertRaises(Error,invoke,'get_knowledge',other,target=n['id'])
        self.assertTrue(invoke('get_context',query='速度')['items'])
        self.note(id=n['id'],base=1,body='速度的新结论')
        self.assertRaises(Error,invoke,'get_knowledge',target=n['id'])
        self.assertFalse(invoke('search_knowledge',query='速度'))
        self.do('grant',client=c['id'],action='revoke')
        self.assertRaises(Error,invoke,'get_policy')

    def test_modes(self):
        def submit(c,stage=None,**extra):
            return bridge.call(self.store,c['token'],'submit_knowledge',dict(stage=stage or self.stage,**extra))
        a,b,c,d=[self.do('client',name=x,mode=x) for x in 'ABCD']
        self.assertRaises(Error,submit,a)
        self.assertEqual('archived',submit(a,dict(self.stage,trigger='manual'))['status'])
        self.assertRaises(Error,submit,b)
        ticket=self.do('grant',action='ticket',client=b['id'])['ticket']
        submit(b,ticket=ticket)
        self.assertRaises(Error,submit,b,dict(self.stage,revision=2),ticket=ticket)
        f=submit(c)
        self.assertEqual('draft',f['status'])
        self.assertEqual(2,len(self.do('board')['stages']))
        self.assertEqual(1,len(self.do('board')['drafts']))
        self.do('draft',id=f['receipt'],action='accept')
        self.assertRaises(Error,self.do,'draft',id=f['receipt'],action='accept')
        x=submit(d)
        self.assertEqual(x['receipt'],submit(d)['receipt'])
        self.assertTrue(submit(d)['duplicate'])
        self.assertEqual(4,len(self.do('board')['stages']))
        self.assertRaises(Error,submit,d,dict(self.stage,title='不同内容'))
        self.assertRaises(Error,submit,d,dict(self.stage,raw_included=True))
        self.assertRaises(Error,bridge.call,self.store,a['token'],'get_receipt',{'receipt':x['receipt']})
        self.assertRaises(Error,bridge.call,self.store,d['token'],'search_knowledge',{'query':'轨迹'})

    def test_http(self):
        srv=self.serve(make_server(self.store,0))
        def req(route,method='GET',headers=None,data=None):
            with contextlib.closing(http.client.HTTPConnection(srv.host,timeout=3)) as c:
                c.request(method,route,body=data,headers=headers or {})
                r=c.getresponse()
                return r.status,r.headers,r.read()
        self.assertEqual('127.0.0.1',srv.server_address[0])
        headers={'Content-Type':'application/json','X-ThoughtFlow':'local','Origin':'http://'+srv.host}
        self.assertEqual(404,req('/start?ticket=obsolete')[0])
        for path,method,body in [('/','GET',None),('/v2/board','POST',b'{}'),('/v2/demo','POST',b'{}')]:
            status,response,_=req(path,method,headers,body)
            self.assertEqual(200,status)
            self.assertNotIn('Set-Cookie',response)
        for extra in ({},{'Cookie':'tf_'+str(srv.server_port)+'=old'}):
            status,_,data=req('/v2/board','POST',headers|extra,b'{}')
            self.assertEqual(200,status)
            self.assertEqual(2,len(json.loads(data)['notes']))
        for key in headers:
            missing={k:v for k,v in headers.items() if k!=key}
            self.assertEqual(403,req('/v2/board','POST',missing,b'{}')[0])
        for extra in ({'Origin':'http://bad.test'},{'Host':'bad.test'},{'Content-Type':'text/plain'}):
            self.assertEqual(403,req('/v2/board','POST',headers|extra,b'{}')[0])
        self.assertEqual(413,req('/v2/board','POST',headers,b'')[0])
        self.assertEqual(404,req('/other','POST',headers,b'{}')[0])
        self.assertEqual(403,req('/',headers={'Host':'bad.test'})[0])
        self.assertEqual(404,req('/../thoughtflow/store.py')[0])
        for path in ('/','/app.js','/writing.js','/editor.js','/style.css','/lib/editor.js','/kernel/worker.js'):
            self.assertEqual(200,req(path)[0])

    def test_stale_job(self):
        n=self.note()
        self.do('analyze',id=n['id'],rev=1)
        before=ai.local_analysis
        def race(a,concepts):
            self.note(id=a['id'],base=a['rev'],body='新版本')
            return before(a,concepts)
        with mock.patch.object(ai,'local_analysis',race):
            self.assertTrue(ai.tick(self.store))
        self.assertFalse(self.do('get',id=n['id'])['analyses'])
        self.do('analyze',id=n['id'],rev=2)
        self.do('settings',level=0)
        self.drain()
        self.assertFalse(self.do('get',id=n['id'])['analyses'])
        self.assertIsNone(self.do('board')['recommendation'])
        self.do('analyze',id=n['id'],rev=2)
        self.drain()
        self.assertEqual('本地摘录',self.do('get',id=n['id'])['analyses'][0]['method'])

    def test_compatible(self):
        calls=[]
        class Fake(http.server.BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                calls.append((self.path,data))
                content=json.dumps(dict(conclusion='短答',condition='演示条件',question='下一步？',
                                        quote='速度' if len(calls)<3 else '虚构',concepts=['速度']))
                raw=json.dumps(dict(choices=[dict(message=dict(content=content))])).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(raw)
        srv=self.serve(http.server.HTTPServer(('127.0.0.1',0),Fake))
        n=self.note(body='速度\n不发送的行')
        self.assertRaises(Error,self.do,'chat',confirm=True,question='问题',thread='s')
        with mock.patch.dict(os.environ,THOUGHTFLOW_BASE_URL='https://example.invalid/v1'):
            self.assertRaises(Error,ai.endpoint)
        with mock.patch.dict(os.environ,THOUGHTFLOW_BASE_URL=f'http://127.0.0.1:{srv.server_port}/v1'):
            self.do('settings',level=3,model=ai.MODELS[0],auto_model=True,chat_archive=True)
            self.do('chat',thread='s',target=n['id'],rev=1,quote='速度',question='问题',confirm=True)
            self.assertNotIn('不发送的行',calls[0][1]['messages'][1]['content'])
            self.app.expire()
            with self.app.lock:
                self.app.chats['s']['due']=1
            self.app.expire()
            st=self.asset(self.do('board')['stages'][0])
            self.assertEqual(n['id'],st['refs'][0]['id'])
            self.do('settings',level=3,model=ai.MODELS[1],auto_model=True)
            for i in range(2):
                self.do('analyze',id=n['id'],rev=1)
                self.drain()
            self.assertEqual(['deepseek4.1-flash','Qwen4-35B-A3B','Qwen4-35B-A3B'],
                             [c[1]['model'] for c in calls])
            self.assertTrue(all(c[0]=='/v1/chat/completions' for c in calls))
            self.assertEqual(1,len(self.do('get',id=n['id'])['analyses']))
            self.assertEqual('failed',self.do('board')['jobs'][0]['status'])
            self.assertEqual('速度',self.do('get',id=n['id'])['analyses'][0]['refs'][0]['quote'])
            self.store.verify()

    def test_stdio(self):
        import asyncio,sys
        try:
            from mcp import ClientSession,StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError:
            self.skipTest('optional mcp SDK not installed')
        client=self.do('client',name='stdio',mode='C',readable=False)
        async def run():
            config=StdioServerParameters(command=sys.executable,
                args=['-m','thoughtflow','--root',str(self.store.root),'mcp'],
                env=dict(os.environ,THOUGHTFLOW_CLIENT_TOKEN=client['token']),cwd=ROOT)
            async with stdio_client(config) as pair:
                async with ClientSession(*pair) as s:
                    await s.initialize()
                    self.assertEqual(6,len((await s.list_tools()).tools))
                    result=await s.call_tool('submit_knowledge',{'stage':self.stage})
                    self.assertFalse(result.isError,result.content)
                    payload=result.structuredContent or json.loads(result.content[0].text)
                    self.assertEqual('draft',payload['status'])
        asyncio.run(asyncio.wait_for(run(),20))
        self.assertEqual(1,len(self.do('board')['drafts']))



class Evolution(Case):
    def test_amend(self):
        note=self.note()
        c=self.do('card',target=note['id'],rev=1,title='变化',quote='速度',conclusion='判断 A')
        other=self.do('stage',**self.stage)
        payload=dict(id=c['id'],base=1,reason='发现限定条件',conclusion='判断 B',
                     condition='固定曲线',target=other['id'],rev=1,quote='变成原来的一半')
        self.assertRaises(Error,self.do,'amend',**dict(payload,quote='查不到这句话'))
        new=self.do('amend',**payload)
        self.assertEqual(2,len(new['refs']))
        self.assertRaises(Error,self.do,'amend',**payload)
        self.assertEqual('判断 A',self.do('get',id=c['id'],rev=1)['asset']['body'])
        md=self.do('evidence',id=c['id'],rev=2)['markdown']
        self.assertIn('判断 A',md)
        self.assertIn('判断 B',md)
        self.assertIn('发现限定条件',md)
        self.assertIn('合成对话 1',md)
        self.assertEqual(3,self.store.verify()['references'])

    def test_adopt(self):
        n=self.note()
        with mock.patch.dict(os.environ,THOUGHTFLOW_BASE_URL='http://localhost:1/v1'):
            self.do('settings',level=3,model=ai.MODELS[0],auto_model=True)
            self.do('analyze',id=n['id'],rev=1)
            result=dict(conclusion='候选',condition='',quote='速度',question='',concepts=['速度','时间缩放','不存在'])
            with mock.patch.object(ai,'complete',return_value=json.dumps(result)):
                self.drain()
            a=self.do('get',id=n['id'])['analyses'][0]
            self.assertFalse(self.do('board')['concepts'])
            self.assertRaises(Error,self.do,'adopt',analysis=a['id'],name='不存在')
            c=self.do('adopt',analysis=a['id'],name='时间缩放')
            self.assertEqual(1,c['refs'][0]['rev'])
            self.assertEqual(n['id'],c['parent'])
            self.note(id=n['id'],base=1,body='新版')
            self.assertRaises(Error,self.do,'adopt',analysis=a['id'],name='速度')

    def test_interrupted_replay(self):
        from thoughtflow import store
        write=store.atomic
        def interrupt(path,raw):
            write(path,raw)
            if path.parent.name=='commits':
                raise OSError('模拟清单落盘后、SQLite 提交前中断')
        with mock.patch.object(store,'atomic',interrupt):
            self.assertRaises(OSError,self.note)
        reopened=Store(self.store.root)
        self.assertEqual(1,reopened.verify()['objects'])
        self.assertEqual(1,len(self.do('query',q='速度')))
        self.assertEqual(1,len(self.do('query',q='速度')))
        next((self.store.vault/'commits').glob('*.json')).unlink()
        self.assertRaises(Error,reopened.verify)


    def test_instance(self):
        from thoughtflow.server import owner
        with owner(self.store):
            with self.assertRaises(Error):
                with owner(self.store):
                    pass
            self.note()
        with owner(self.store):
            self.assertEqual(1,len(self.do('query',q='速度')))

    def test_local_tags(self):
        a=self.note(tags=['标签一'])
        self.do('analyze',id=a['id'],rev=1)
        self.drain()
        self.note(id=a['id'],base=1,tags=['标签二'])
        self.assertEqual(1,len(self.do('query',tag='标签二')))
        self.assertEqual(0,len(self.do('query',tag='标签一')))
        self.assertFalse(any(j['status']=='queued' for j in self.do('board')['jobs']))

