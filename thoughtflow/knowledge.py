"""Commands shared by the browser, the CLI and the bounded MCP adapter."""
import json
import re
import time
import uuid
from .store import (Error, check, uid, now, terms, cite, body, source, parts, dumps,
                    digest, SEARCHABLE)


def field(s, maxlen=250, optional=False):
    check(isinstance(s,str) and len(s)<=maxlen and (optional or s.strip()),
          f'请填写有效内容，长度不超过 {maxlen} 字')
    return s.strip()


def tags(items):
    check(isinstance(items,list) and len(items)<=50, '标签过多')
    return list(dict.fromkeys(field(t,60) for t in items if t))


def summary(row):
    return dict(id=row['id'], rev=row['rev'], title=row['title'], kind=row['kind'],
                updated_at=row['updated'], parent=row['parent'], tags=json.loads(row['tags']),
                summary=row['summary'], **json.loads(row['extra']))


def query(s, q='', kind='', tag='', limit=60, offset=0, client=None):
    limit,offset = max(1,min(100,int(limit))), max(0,int(offset))
    words = field(q,150,True)
    check(not kind or kind in SEARCHABLE,'不支持的检索类型')
    sql = 'SELECT h.* FROM idx.heads h '
    cond, args = [], []
    if client:
        sql += 'JOIN grants g ON g.target=h.id AND g.rev=h.rev '
        cond.append('g.client=?')
        args.append(client)
    rank = ''
    if words:
        tok = terms(words).split()
        if tok:
            sql += 'JOIN idx.fts f ON h.id=f.id '
            cond.append('fts MATCH ?')
            args.append(' AND '.join('"'+t+'"' for t in dict.fromkeys(tok)))
            rank = 'bm25(fts,0,5,1),'
        else:
            cond.append("instr(h.title||h.summary,?)>0")
            args.append(words)
    if kind:
        cond.append('h.kind=?')
        args.append(kind)
    else:
        cond.append('h.kind IN ('+','.join('?' for _ in SEARCHABLE)+')')
        args.extend(SEARCHABLE)
    if tag:
        cond.append('EXISTS (SELECT 1 FROM json_each(h.tags) WHERE value=?)')
        args.append(tag)
    results = []
    for row in s.all(sql+'WHERE '+' AND '.join(cond)+' ORDER BY '+rank+
                     'h.updated DESC,h.rowid DESC LIMIT ? OFFSET ?', (*args,limit,offset)):
        obj = summary(row)
        if words:
            a=s.get(row['id'])
            at,txt=next(((x,t) for x,t in parts(a) if words.casefold() in t.casefold()),('标题或分词命中',obj['summary']))
            i=max(0,txt.casefold().find(words.casefold())-45)
            obj.update(locator=at,summary=txt[i:i+180])
        results.append(obj)
    return results


def enqueue(s, a, reason, delay=0, force=False):
    cfg = s.config()
    s.db.execute("UPDATE jobs SET status='superseded',updated=? WHERE target=? "
                 "AND status IN ('queued','running','retry_wait')", (now(),a['id']))
    if not force and cfg['level']==0:
        return None
    job=uid('jb')
    s.db.execute('INSERT INTO jobs(id,target,rev,reason,due,status,epoch,updated) VALUES(?,?,?,?,?,?,?,?)',
                 (job,a['id'],a['rev'],reason,time.time()+delay,'queued',cfg['epoch'],now()))
    return job


def validate_book(book):
    check(isinstance(book,dict) and book.get('nbformat')==4 and
          isinstance(book.get('metadata'),dict) and 'thoughtflow_asset' not in book['metadata'],
          '需要 Jupyter 4.x 文件。导入受管笔记时请先从工作台导出')
    cells = book.get('cells')
    check(isinstance(cells,list) and len(cells)<=3000,'单篇最多 3000 个单元')
    seen=set()
    for c in cells:
        check(isinstance(c,dict) and c.get('cell_type') in ('markdown','code','raw'), '无效单元')
        src=c.get('source')
        check(isinstance(src,str) or isinstance(src,list) and all(isinstance(i,str) for i in src),'无效单元内容')
        check(isinstance(c.setdefault('metadata',{}),dict),'单元元数据无效')
        if c['cell_type']=='code':
            out=c.setdefault('outputs',[])
            check(isinstance(out,list) and all(isinstance(o,dict) for o in out),'输出格式不正确')
            check(c.setdefault('execution_count',None) is None or type(c['execution_count']) is int,'执行序号应为整数')
        key=c.get('id') or uuid.uuid4().hex
        check(isinstance(key,str) and re.fullmatch(r'[\w-]{1,64}',key,re.ASCII) and key not in seen,'单元 ID 无效或重复')
        c['id']=key
        seen.add(key)
    book['nbformat_minor']=max(5,int(book.get('nbformat_minor',5)))
    return book


def save_note(s,d):
    oid=d.get('id')
    old = s.get(oid) if oid else None
    if old:
        check(old['kind']=='note' and old['rev']==d.get('base'),'笔记已在别处更新，请重新核对',409)
    info=dict(tags=tags(d.get('tags',[])),question=field(d.get('question',''),1200,True))
    if d.get('book') is not None:
        info.update(format='ipynb',book=validate_book(d['book']))
    else:
        check(isinstance(d.get('body'),str),'缺少正文')
        info.update(format='md',body=d['body'],blocks=d.get('blocks',[]),attachments=d.get('attachments',{}))
    title=field(d.get('title'))
    if old and old.get('book') and d.get('book') is None:
        check(d.get('replace_book') is True,'禁止隐式丢弃代码和输出')
    if old and all(old.get(k)==v for k,v in info.items()) and old['title']==title:
        return old
    a=s.put('note',title,oid=oid,base=d.get('base',0),**info)
    if old and all(a.get(key)==old.get(key) for key in ('body','book','question','attachments')):
        s.db.execute("UPDATE jobs SET status='superseded' WHERE target=? "
                     "AND status IN ('queued','retry_wait','running')",(a['id'],))
    else:
        enqueue(s,a,'笔记更新',s.config()['debounce'])
    return a


def add_concept(s,name,explanation='',target=None,owner='human',state='confirmed'):
    name=field(name,90)
    check(not s.one("SELECT 1 FROM idx.heads WHERE kind='concept' AND title=? AND parent=?",
                    (name, target['id'] if target else '')), '当前语境已有该知识点',409)
    return s.put('concept',name,body=field(explanation,2600,True),parent=target['id'] if target else '',
                 owner=owner,state=state,refs=[cite(target)] if target else [],tags=target.get('tags',[]) if target else [])


def make_card(s,d):
    origin=s.get(d['target'],d['rev'])
    check(origin['kind'] in ('stage','run','source','note','analysis','concept'), '不支持此来源')
    quote=field(d.get('quote',''),900,True)
    check(quote,'请摘录一段原文作为证据')
    ref=cite(origin,quote)
    ref['quote']=quote
    refs=[ref]
    if origin['kind']=='analysis':
        refs.extend(origin['refs'])
    return s.put('card',field(d['title']),body=field(d['conclusion'],8000),
                 condition=field(d.get('condition',''),1400,True),refs=refs,parent=origin['id'],
                 tags=tags(d.get('tags',origin.get('tags',[]))))


def add_run(s,d):
    a=s.get(d['target'],d['rev'])
    check(a['kind']=='note' and a.get('book'),'请选择包含代码的 Notebook')
    cell=next((c for c in a['book']['cells'] if c.get('id')==d.get('cell') and c['cell_type']=='code'),None)
    check(cell and source(cell).strip() and d.get('confirmed') is True,'请选择代码单元并确认本人操作')
    check(not (cell['metadata'].get('thoughtflow_output_stale') or cell['metadata'].get('zhiyu_output_stale')),
          '代码已改变，请先重跑')
    i=a['book']['cells'].index(cell)
    ref=dict(id=a['id'],rev=a['rev'],locator=f"单元 {i+1} · {cell['id']}",quote=source(cell)[:250])
    concept=cell['metadata'].get('thoughtflow_topic')
    if concept and concept!=a['id']:
        bound=s.one("SELECT id FROM idx.heads WHERE kind='concept' AND id=? AND parent=?",(concept,a['id']))
        if not bound:
            concept=None
    return s.put('run','实验 · '+a['title'][:230],parent=a['id'],refs=[ref],concept=concept,
                 code_digest=digest(source(cell).encode()),cell=cell['id'],operated_by='human',
                 environment=field(d['environment']),params=field(d['params'],1500),
                 body=field(d['observation'],5000), tags=a['tags'],output_count=len(cell.get('outputs',[])))


def feedback(s,d):
    obj=s.get(d['target'])
    check(obj['kind'] in SEARCHABLE,'选择有效对象')
    op=d['action']
    if op=='rate':
        check(obj['kind']=='concept','请先选择一个知识点语境')
        scores=d.get('ratings',{})
        check(scores and set(scores)<= {'intuition','variables','limits','application','derivation'}
              and all(v in ('clear','partial','unsure',None) for v in scores.values()),'自评内容无效')
        return s.put('review',obj['title'],parent=obj['id'],ratings=scores,body=field(d.get('comment',''),900,True))
    check(op in ('defer','resume','predicted','done','continue'),'未知操作')
    return s.put('directive',obj['title'],state=op,parent=obj['id'],refs=[cite(obj)],
                 body=field(d.get('memo',''),1500, True))


RELATIONS = {'related_to':'相关','requires':'依赖','challenges':'质疑','supports':'支持'}


def propose(s,x,y,evidence,reason,rel='related_to',owner='ai'):
    check(rel in RELATIONS and x!=y,'关系类型或端点无效')
    check(all(s.get(v)['kind']=='concept' for v in [x,y]),'仅允许关联知识点')
    if rel=='related_to':
        x,y=sorted((x,y))
    key=f'{x}/{rel}/{y}'
    if any(a.get('parent')==key for a in s.changes.values()):
        return None
    row=s.one("SELECT id FROM idx.heads WHERE kind='edge' AND parent=?", (key,))
    if row:
        old=s.get(row['id'])
        obsolete=any(s.current(r['id'])!=r['rev'] for r in old['refs'])
        if old['state']!='rejected' and obsolete and old['owner']=='ai' and (
                {r['id'] for r in old['refs']} == {r['id'] for r in evidence}):
            return s.revise(old,refs=evidence,reason=field(reason,1200),state='proposed',updated_evidence=True)
        return None
    return s.put('edge',RELATIONS[rel],src=x,dst=y,relation=rel,parent=key,
                 reason=field(reason,1200),refs=evidence,owner=owner,
                 state='confirmed' if owner=='human' else 'proposed')


def decide(s,items):
    check(isinstance(items,list) and 0<len(items)<=60,'请选择 1 至 60 条关系')
    check(len({v['id'] for v in items})==len(items),'同一条关系重复提交')
    changed=[]
    for entry in items:
        a=s.get(entry['id'])
        check(a['kind']=='edge' and a['rev']==entry['base'],'提案已更新，请重新核对',409)
        op=entry['action']
        if op=='undo':
            check(a['rev']>1 and not a.get('updated_evidence'),'找不到上个决定')
            prev=s.get(a['id'],a['rev']-1)
            change={k:prev[k] for k in ('state','reason')}
        else:
            check(op in ('confirmed','rejected','deferred'),'未知操作')
            check(a['state'] in ('proposed','deferred'),'已经处理',409)
            if op=='confirmed':
                check(all(s.current(r['id'])==r['rev'] for r in a['refs']),
                      '证据已更新，请重新分析后核对新证据',409)
            change={'state':op,'reason':field(entry.get('reason',a['reason']),1200)}
        b=s.revise(a,updated_evidence=False,**change)
        changed.append(dict(id=b['id'],base=a['rev'],rev=b['rev'],action=op))
    return s.put('decision','本人审核知识关系',items=changed)


def board(s):
    cfg=s.config()
    notes=query(s,kind='note',limit=24)
    stages=query(s,kind='stage',limit=20)
    concepts=s.list('concept',limit=160)
    reviews={}
    for r in reversed(s.list('review',limit=600)):
        reviews.setdefault(r['parent'],{}).update(r['ratings'])
    prefs={}
    for row in s.all("SELECT id FROM idx.heads WHERE rowid IN "
                     "(SELECT MAX(rowid) FROM idx.heads WHERE kind='directive' GROUP BY parent)"):
        r=s.get(row['id'])
        prefs[r['parent']]=r
    edges=s.list('edge',limit=300)
    for a in edges:
        a['stale']=any(s.current(r['id'])!=r['rev'] for r in a['refs'])
    runs=query(s,kind='run',limit=25)
    jobs=[dict(r) for r in s.all('SELECT * FROM jobs ORDER BY updated DESC,rowid DESC LIMIT 30')]
    goals=s.list('goal',limit=20)
    candidates=[]
    for x in notes+stages+concepts:
        k=x['id']
        pref=prefs.get(k,{})
        if pref.get('state') in ('defer','done') or prefs.get(x.get('parent'),{}).get('state')=='defer':
            continue
        if any(r['parent']==k for r in runs) and not x.get('question'):
            continue
        weak='unsure' in reviews.get(k,{}).values()
        predicted=pref.get('state')=='predicted'
        analyses=s.list('analysis',k,1)
        tip=analyses[0] if analyses and analyses[0]['refs'][0]['rev']==x['rev'] else {}
        issue=x.get('question') or tip.get('question')
        if not (issue or predicted or weak):
            continue
        target=k if x['kind']!='concept' or not x['parent'] else x['parent']
        goal=next((g for g in goals if g.get('parent')==target and g.get('state')=='active'),None)
        if predicted:
            question='只改变一个条件，结果和你的预测一致吗？'
            why='你写下了预测。可以到原笔记亲自做一次对照。'
        elif weak:
            question='哪些条件改变后，这个结论可能不成立？'
            why='你在这个语境标记过“不稳”。'
        else:
            question=issue
            why=('你在这里留了问题。' if x.get('question') else '基于近期材料的建议，尚未自评。')
        if goal:
            why+=' 关联目标为'+goal['title']+'。'
        candidates.append(((int(predicted or weak),int(bool(x.get('question'))),int(bool(goal)),x['updated_at']),
                           dict(id=k,target=target,kind=x['kind'],title=x['title'],question=question,
                                why=why,action='实验' if predicted else '回忆',rev=x['rev'])))
    reco=max(candidates,key=lambda p:p[0])[1] if candidates and cfg['level']>=3 else None
    return dict(config=cfg,notes=notes,stages=stages,concepts=concepts,reviews=reviews,goals=goals,
                edges=edges,runs=runs,jobs=jobs,recommendation=reco,
                paused=[d for d in prefs.values() if d['state']=='defer'],
                drafts=[dict(r) for r in s.all("SELECT id,client FROM receipts WHERE status='draft'")],
                counts=dict(s.all('SELECT kind,count(*) FROM idx.heads GROUP BY kind')),
                clients=[dict(r) for r in s.all(
                    'SELECT id,name,mode,readable,enabled,resource FROM clients '
                    'LEFT JOIN remote_clients ON client=id')])

