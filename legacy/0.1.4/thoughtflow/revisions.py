"""Explicit, version-checked amendments to a human conclusion."""
from .knowledge import field,tags
from .store import check,cite


def amend(s,d):
    old=s.get(d['id'])
    check(old['kind']=='card' and old['rev']==d['base'],'结论已更新，请先核对最新版本',409)
    refs=list(old['refs'])
    if d.get('target'):
        target=s.get(d['target'],d['rev'])
        check(target['kind'] in ('stage','note','source','run','concept','analysis'),'不支持此引文类型')
        quote=field(d['quote'],900)
        r=cite(target,quote)
        r['quote']=quote
        check(r not in refs,'卡片已经记录了这处引文')
        refs.append(r)
        if target['kind']=='analysis':
            refs.extend(r for r in target['refs'] if r not in refs)
    return s.revise(old,title=field(d.get('title',old['title'])),
                    body=field(d.get('conclusion',old['body']),8000),
                    condition=field(d.get('condition',old.get('condition','')),1400,True),
                    reason=field(d['reason'],1200),refs=refs,
                    tags=tags(d.get('tags',old.get('tags',[]))))


def adopt(s,d):
    from .knowledge import add_concept,enqueue
    candidate=s.get(d['analysis'])
    check(candidate['kind']=='analysis' and d['name'] in candidate['names'],'候选知识点不匹配')
    a=s.get(candidate['parent'])
    check(a['rev']==candidate['refs'][0]['rev'],'原文已变更，请重新分析',409)
    name=field(d['name'],90)
    ref=cite(a,name)
    c=add_concept(s,name,d.get('description',''),a)
    c['refs']=[ref]
    c['suggested_by']=candidate['id']
    enqueue(s,a,'本人采纳知识点')
    return c
