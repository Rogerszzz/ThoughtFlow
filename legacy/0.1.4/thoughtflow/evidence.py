"""Portable Markdown for a confirmed card. Never emit host paths or auth data."""
import re
from .store import check, verify_ref


def line(value):
    return re.sub(r'([\\\x60*_{}\[\]()<>#!|])',r'\\\1',' '.join(str(value).splitlines()))


def block(value):
    fence='`'*(max([2]+[len(x) for x in re.findall(r'`+',str(value))])+1)
    return f'\n{fence}text\n{value}\n{fence}\n'


def render(s,oid,rev):
    card=s.get(oid,rev)
    check(card['kind']=='card','请选择结论卡片')
    content=['# '+line(card['title']),'本人记录 · '+card['updated_at'],
             '## 结论',block(card['body']),'## 适用条件与例外',
             block(card.get('condition') or '尚未说明'),'## 引文与依据',
             '以下只核对来源、版本和引文。结论本身仍需人工判断。']
    visited=set()
    def visit(a,depth=0):
        key=(a['id'],a['rev'])
        if key in visited:
            return
        visited.add(key)
        r=s.one('SELECT file,sha FROM idx.revs WHERE id=? AND rev=?',key)
        state='当前版' if s.current(key[0])==key[1] else '已有新版本，此处保留原引用'
        content.extend([f"### {len(visited)} · {line(a['title'])} · v{a['rev']} · {state}",
                        '库内相对路径 `'+r['file']+'`  \nSHA-256 `'+r['sha']+'`'])
        if a.get('origin'):
            p=a['origin']
            content.append('讨论片段 '+line(p['conversation_key'])+' / '+line(p['segment_key'])+
                           ' · 修订 '+str(p['revision']))
            for c in p['claims']:
                content.extend(['来源端角色 '+line(c['speaker']),block(c['statement'])])
                for k,label in [('condition','条件'),('basis','依据'),('refs','原始定位（按提交内容保留）')]:
                    if c.get(k):
                        content.append(label+'　'+line('、'.join(c[k]) if k=='refs' else c[k]))
        if a['kind']=='run':
            content.extend(['运行环境　'+line(a['environment']),'输入　'+line(a['params']),
                            '代码 SHA-256 `'+a['code_digest']+'`',block(a['body'])])
        if a['kind']=='source':
            content.append('登记时原文件 SHA-256 `'+a['digest']+'`')
        if a['kind']=='analysis':
            content.append('整理方法　'+line(a['method']))
        for ref in a.get('refs',[]):
            target=s.get(ref['id'],ref['rev'])
            verify_ref(target,ref)
            content.extend(['引用 '+line(target['title'])+' · v'+str(ref['rev'])+
                            ' · '+line(ref['locator']),block(ref['quote'])])
            if depth<10:
                visit(target,depth+1)
    visit(card)
    if rev>1:
        content.append('## 修订沿革')
        for i in range(1,rev+1):
            item=s.get(oid,i)
            previous=s.get(oid,i-1) if i>1 else None
            diff=[r for r in item['refs'] if not previous or r not in previous['refs']]
            content.extend([f"### v{i} · {item['updated_at']}",
                           line(item.get('reason','初次记录' if i==1 else '元数据变动')),
                           block(item['body']), '适用条件　'+line(item.get('condition') or '未说明')])
            for r in diff:
                content.append(f"增加引文 §{r['id']}§ · v{r['rev']} · "+line(r['locator']))
    return '\n\n'.join(content)+'\n'
