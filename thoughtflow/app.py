"""Application use cases. No HTTP or MCP protocol code belongs here."""
import base64
import json
import os
from pathlib import Path
import threading
import time

from . import VERSION
from . import assistant as ai, bridge, knowledge as k, ingest, revisions
from .store import Error, check, uid, now, body, cite, dumps

ROOT=Path(__file__).resolve().parents[1]


def demo(s):
    check(not s.one("SELECT 1 FROM idx.heads LIMIT 1"),'示例仅可装入空库',409)
    data=json.loads((ROOT/'examples/B01-case.json').read_bytes())
    n=k.save_note(s,data['note'])
    for name in data['concepts']:
        k.add_concept(s,name,target=n)
    for raw in data['stages']:
        bridge.archive(s,'demo',bridge.stage_payload(raw))
    practice=k.save_note(s,dict(title='时间缩放实验 · 自行运行',tags=['轨迹规划','示例'],
                                book=json.loads((ROOT/'examples/B01.ipynb').read_bytes())))
    s.put('goal','能判断非零接缝是否连续，并说清适用条件',state='proposed',parent=n['id'])
    k.enqueue(s,n,'示例笔记已导入')
    return {'note':n['id'],'experiment':practice['id']}


def info(s):
    data=k.board(s)
    remote=bool(os.getenv('THOUGHTFLOW_BASE_URL'))
    try:
        base=ai.endpoint()
    except Error:
        base=''
    profiles=list(ai.MODELS)
    extra=os.getenv('THOUGHTFLOW_MODEL')
    if extra and extra not in profiles:
        profiles.append(extra)
    data.update(version=VERSION,library=s.store.id,profiles=profiles,
                mcp_url=bridge.remote_url(),
                endpoint=base or ('地址未获准' if remote else ''),connected=bool(base))
    return data


def detail(s,d):
    a=s.get(d['id'],d.get('rev'))
    knd=a['kind']
    analyses=s.list('analysis',a['id'],6) if knd in ('source','note','stage','run','concept') else []
    linked=s.all("SELECT * FROM idx.heads WHERE parent=? AND kind IN ('run','concept','card','goal','review') ORDER BY updated DESC LIMIT 60",(a['id'],))
    share=s.all('SELECT client FROM grants WHERE target=? AND rev=?',(a['id'],a['rev']))
    return dict(asset=a,latest=s.current(a['id']),analyses=analyses,
                linked=[k.summary(r) for r in linked],grants=[row['client'] for row in share],
                original_tracked=bool(s.one("SELECT id FROM paths WHERE id=?", (a['id'],))))


def execute(s,action,d):
    if action=='board':
        return info(s)
    if action=='timeline':
        return s.list('directive',limit=60)
    if action=='get':
        return detail(s,d)
    if action=='query':
        return k.query(s,d.get('q',''),d.get('kind',''),d.get('tag',''),d.get('limit',60),d.get('offset',0))
    if action=='save':
        n=k.save_note(s,d)
        return {'id':n['id'],'rev':n['rev'],'format':n['format']}
    if action=='demo':
        return demo(s)
    if action=='retag':
        a=s.get(d['id'])
        check(a['rev']==d['base'] and a['kind'] in k.SEARCHABLE,'类型或版本有误',409)
        b=s.revise(a,tags=k.tags(d['tags']),**({'reason':'修改标签'} if a['kind']=='card' else {}))
        s.db.execute("UPDATE jobs SET status='superseded' WHERE target=? AND status IN ('queued','retry_wait','running')",(a['id'],))
        return {'rev':b['rev']}
    if action=='stage':
        a=bridge.archive(s,'web',bridge.stage_payload(d))
        return {'id':a['id']}
    if action=='concept':
        a=s.get(d['target']) if d.get('target') else None
        c=k.add_concept(s,d['name'],d.get('description',''),a)
        if a:
            k.enqueue(s,a,'本人新增知识点')
        return c
    if action=='link':
        a=s.get(d['target'])
        x=k.propose(s,d['x'],d['y'],[cite(a,k.field(d['quote'],900))],d['reason'],d['relation'],'human')
        check(x,'已有相同关系或候选，请在图谱中查看',409)
        return x
    if action=='decide':
        return k.decide(s,d['items'])
    if action=='analyze':
        a=s.get(d['id'])
        check(a['kind'] in ('note','stage','source','run','concept') and a['rev']==d['rev'],'需要当前可分析的材料',409)
        return {'job':k.enqueue(s,a,'本人要求立即分析',force=True)}
    if action=='cancel':
        s.db.execute("UPDATE jobs SET status='cancelled',updated=? WHERE id=? AND status IN ('queued','running','retry_wait')",
                     (now(),d['id']))
        return {'ok':True}
    if action=='run':
        a=k.add_run(s,d)
        k.enqueue(s,a,'本人归档实验')
        s.put('directive','观察已提交',state='done',parent=a['parent'],refs=[cite(a)])
        return a
    if action=='evidence':
        from .evidence import render
        return {'markdown':render(s,d['id'],d['rev'])}
    if action=='amend':
        return revisions.amend(s,d)
    if action=='adopt':
        return revisions.adopt(s,d)
    if action=='card':
        return k.make_card(s,d)
    if action=='feedback':
        return k.feedback(s,d)
    if action=='goal':
        if d.get('id'):
            a=s.get(d['id'])
            check(a['kind']=='goal' and d['state'] in ('active','paused','completed','closed')
                  and a['rev']==d['base'],'目标状态或版本无效',409)
            return s.revise(a,state=d['state'])
        parent=d.get('target') or ''
        if parent:
            s.get(parent)
        return s.put('goal',k.field(d['title']),body=k.field(d.get('criteria',''),1500,True),
                     parent=parent,state='active')
    if action=='client':
        return bridge.create_client(s,d)
    if action=='grant':
        return bridge.permissions(s,d)
    if action=='draft':
        return bridge.draft(s,d)
    if action=='settings':
        return ai.update_config(s,d)
    raise Error('未知操作',404)


class Application:
    def __init__(self,store):
        self.store=store
        self.lock=threading.RLock()
        self.chats={}

    def call(self,action,d):
        check(isinstance(d,dict),'需要 JSON 对象')
        if action=='upload':
            raw=base64.b64decode(d['data'],validate=True)
            parsed=ingest.prepare(d['name'],raw)
            with self.store.tx() as s:
                a=ingest.register(s,d['name'],parsed,d.get('tags',[]))
                return {'id':a['id'],'rev':a['rev']}
        if action in ('chat','close-chat','forget-chat'):
            return self.discuss(action,d)
        with self.store.tx() as s:
            return execute(s,action,d)

    def discuss(self,action,d):
        key=k.field(d.get('thread'),80)
        if action=='forget-chat':
            with self.lock:
                self.chats.pop(key,None)
            return {'ok':True}
        if action=='close-chat':
            with self.lock:
                return self.archive_thread(key)
        with self.lock:
            thread=self.chats.setdefault(key,dict(turns=[],busy=False,due=None))
            check(not thread['busy'],'上一条回答仍在生成中',409)
            thread['busy']=True
            thread['due']=None
        try:
            with self.store.tx() as s:
                cfg=s.config()
            answer=ai.chat(self.store,d)
            with self.lock:
                if self.chats.get(key) is thread and cfg['chat_archive']:
                    if thread.get('epoch')!=cfg['epoch']:
                        thread['turns'].clear()
                    thread['turns'].append([d['question'],answer['answer'][:3500],answer['ref']])
                    thread['turns']=thread['turns'][-12:]
                    thread['epoch']=cfg['epoch']
                    thread['due']=time.time()+900
            return answer
        finally:
            with self.lock:
                thread['busy']=False
                if not thread['turns']:
                    self.chats.pop(key,None)

    def archive_thread(self,key):
        t=self.chats.get(key)
        check(t and t['turns'] and not t['busy'],'本段未开启收录或仍在生成中')
        with self.store.tx() as s:
            cfg=s.config()
            if not cfg['chat_archive'] or cfg['epoch']!=t['epoch']:
                self.chats.pop(key,None)
                return {'cancelled':True}
            rows=t['turns']
            p=dict(conversation_key=key,segment_key=uid('sg'),title=rows[0][0][:90],
                   questions=[{'text':q[:1200]} for q,_,_ in rows],claims=[
                       dict(statement=answer[:800],speaker='assistant',refs=['回答 '+str(i+1)])
                       for i,(_,answer,_) in enumerate(rows)])
            a=bridge.archive(s,'web-chat',bridge.stage_payload(p),refs=[r for _,_,r in rows if r])
        self.chats.pop(key,None)
        return {'id':a['id']}

    def expire(self):
        with self.lock:
            for key,t in list(self.chats.items()):
                if not t['busy'] and t['due'] and t['due']<=time.time():
                    self.archive_thread(key)

