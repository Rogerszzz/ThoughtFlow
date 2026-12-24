"""Local full-text search over active indexed note versions."""
import json

from .store import check, terms, parts, SEARCHABLE


def field(s, maxlen=250, optional=False):
    check(isinstance(s,str) and len(s)<=maxlen and (optional or s.strip()),
          f'请填写有效内容，长度不超过 {maxlen} 字')
    return s.strip()


def summary(row):
    return dict(id=row['id'], rev=row['rev'], title=row['title'], kind=row['kind'],
                updated_at=row['updated'], parent=row['parent'], tags=json.loads(row['tags']),
                summary=row['summary'], **json.loads(row['extra']))


def query(s, q='', kind='', tag='', limit=60, offset=0):
    limit,offset = max(1,min(100,int(limit))), max(0,int(offset))
    words = field(q,150,True)
    check(not kind or kind in SEARCHABLE,'不支持的检索类型')
    sql = 'SELECT h.* FROM idx.heads h '
    cond, args = [], []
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
