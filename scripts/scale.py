"""Scale smoke test on disposable, synthetic short text. No model or personal library."""
import argparse
import hashlib
import json
import platform
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from thoughtflow.store import Store
from thoughtflow.knowledge import query,board

p=argparse.ArgumentParser()
p.add_argument('--count',type=int,default=50001)
n=p.parse_args().count
if not 100<=n<=100000:
    raise SystemExit('choose 100..100000')
clock=time.perf_counter
with tempfile.TemporaryDirectory(prefix='tf-scale-') as temp:
    db=Store(temp)
    start=clock()
    batch=250
    for pos in range(0,n,batch):
        with db.tx() as s:
            for i in range(pos,min(n,pos+batch)):
                text=f'在固定归一化位移曲线的条件下，时间加倍时对应速度减半。样本 sample{i} 需要单独验证。'
                s.put('source',f'测试文档 {i}',parts=[dict(at='第 1 行',text=text)],
                      format='txt',body=text,tags=[f'组{i%23}'],digest=hashlib.sha256(text.encode()).hexdigest())
    written=clock()-start
    def measure(name,expect,fn):
        durations=[]
        for _ in range(21):
            start=clock()
            with db.tx() as s:
                got=fn(s)
            assert got==expect,(name,got,expect)
            durations.append((clock()-start)*1000)
        return dict(first_ms=round(durations[0],2),warm_median_ms=round(statistics.median(durations[1:]),2),
                    warm_max_ms=round(max(durations[1:]),2))
    q='sample'+str(n-1)
    result=dict(system=platform.system(),python=platform.python_version(),sqlite=sqlite3.sqlite_version,
                count=n,batch=batch,insert_seconds=round(written,2),text_utf8_bytes=len(text.encode()),
                board=measure('board',n,lambda s: board(s)['counts']['source']),
                unique=measure('unique',1,lambda s:len(query(s,q))),
                common=measure('common',30,lambda s:len(query(s,'时间加倍',limit=30))),
                tag=measure('tag',30,lambda s:len(query(s,'时间加倍',tag='组3',limit=30))))
    start=clock()
    info=db.verify()
    assert info['objects']==n and info['revisions']==n
    result['rebuild_verify_seconds']=round(clock()-start,2)
    result['index_bytes']=(db.runtime/'index.sqlite').stat().st_size
    with db.tx() as s:
        assert query(s,q)[0]['title']=='测试文档 '+str(n-1)
    print(json.dumps(result,indent=2))
