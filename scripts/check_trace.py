"""Verify protected sources and evidence links. This does not grant AT approval."""
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]


def require(ok,msg):
    if not ok:
        raise SystemExit('追踪检查失败 · '+msg)


def read(p):
    return (ROOT/p).read_text(encoding='utf-8-sig')


def rows(p):
    return list(csv.reader(read(p).splitlines()))[1:]


def check():
    decisions=read('DECISIONS.md')
    ids=re.findall(r'^### (D\d+)',decisions,re.M)
    require(len(set(ids))==len(ids)>=9,'决策编号重复或缺失')
    sources=json.loads(read('docs/SOURCES.json'))
    require([s['id'] for s in sources]==[f'S{i:02}' for i in range(1,9)],'来源清单')
    for s in sources:
        f=ROOT/s['file']
        require(hashlib.sha256(f.read_bytes()).hexdigest()==s['sha256'],s['file']+' 摘要改变')
        require(s['id'] in decisions and s['file'] in decisions,s['id']+' 缺少指向原件的链接')
    spec=read(sources[0]['file'])
    base=rows(sources[-1]['file'])
    trace=rows('docs/TRACE.csv')
    require(len(base)==len(trace)==len(set(r[0] for r in trace))==55,'55 项必须逐一对应')
    known=set(re.findall(r'    def (test_\w+)\(',read('tests/test_workflow.py')))
    known.update(re.findall(r"test\('(\w+)'",read('tests/test_editor.mjs')))
    known.add('scale')
    for orig,row in zip(base,trace):
        req=row[0]
        require(row[:5]==orig[:3]+orig[6:8] and req in spec and orig[2] in spec,req+' 原文或编号不同')
        decision,status,path,verification,remaining=row[5:]
        require(decision in ids and remaining,req+' 需要决定和缺口')
        if status=='未实现':
            require(not path and not verification,req+' 未实现项不得冒充有测试')
        else:
            require(status=='部分实现' and (ROOT/path).is_file(),req+' 实现路径或状态')
            require(verification in known,req+' 找不到测试入口')
    for f in [ROOT/'README.md',ROOT/'DECISIONS.md',*(ROOT/'docs').glob('*.md')]:
        t=f.read_text(encoding='utf-8')
        for link in re.findall(r'\[[^\]]+\]\(([^()\s]+)\)',t):
            if not link.startswith(('https://','#')):
                require((f.parent/link.split('#')[0]).is_file(),f'{f.name} → {link}')
    print('来源摘要',len(sources),'关键决定',len(ids),'需求',len(trace),dict(Counter(r[6] for r in trace)))


if __name__=='__main__':
    check()
