import argparse
import json
import os
from pathlib import Path
import sys
from . import VERSION, ingest, workspace
from .store import Store, Error, check


def main():
    p=argparse.ArgumentParser(prog='python -m thoughtflow')
    p.add_argument('--version', action='version', version=VERSION)
    p.add_argument('--root')
    sub=p.add_subparsers(dest='cmd',required=True)
    web=sub.add_parser('serve',help='启动本机工作台')
    web.add_argument('--port',type=int,default=17838)
    web.add_argument('--no-browser',action='store_true')
    sub.add_parser('check',help='离线校验文件与引用，重建检索投影')
    sub.add_parser('mcp',help='启动已授权客户端的 stdio 服务')
    sub.add_parser('demo',help='仅向空库加入合成示例')
    reg=sub.add_parser('register',help='按原路径登记文档，只读解析')
    reg.add_argument('paths',nargs='+')
    reg.add_argument('--tag',action='append',default=[])
    workspace.add_commands(sub)
    opts=p.parse_args()
    if opts.cmd=='workspace':
        if not opts.root:
            p.error('workspace 需要在子命令之前显式指定 --root 测试目录')
        return workspace.run(opts)
    if opts.root is None:
        opts.root=os.getenv('THOUGHTFLOW_HOME',str(Path.home()/'ThoughtFlowData'))
    store=Store(opts.root,create=opts.cmd not in ('check','mcp'))
    if opts.cmd=='serve':
        from .server import serve
        serve(store,opts.port,not opts.no_browser)
    elif opts.cmd=='check':
        print(json.dumps(store.verify(),ensure_ascii=False))
    elif opts.cmd=='demo':
        from .app import demo
        with store.tx() as s:
            result=demo(s)
        print('已创建合成示例',result)
    elif opts.cmd=='mcp':
        from .bridge import run_stdio
        run_stdio(store)
    elif opts.cmd=='register':
        failed=0
        for name in opts.paths:
            path=Path(name).resolve()
            try:
                check(path.is_file() and store.root not in path.parents,'只接受数据目录外的文件')
                check(path.stat().st_size<=ingest.MAX,'单文件上限 16 MiB')
                parsed=ingest.prepare(path.name,path.read_bytes())
                with store.tx() as s:
                    a=ingest.register(s,path.name,parsed,opts.tag,path)
                print(path.name,a['id'],'rev',a['rev'])
            except (Error,OSError) as ex:
                print(path.name,str(ex),file=sys.stderr)
                failed+=1
        if failed:
            sys.exit(1)


if __name__=='__main__':
    try:
        main()
    except (OSError,Error,ImportError) as e:
        print('ThoughtFlow ·',str(e),file=sys.stderr)
        sys.exit(1)

