"""Local Markdown, graph, examples and the optional web interface."""
import math
from pathlib import Path
import time

from ..store import Error, check, dumps


def add_commands(sub):
    parser = sub.add_parser("workspace", help="管理本机 Markdown 知识库")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("init", help="在新的测试目录创建知识库")
    actions.add_parser("demo", help="在新工作区创建可编辑的示例笔记")
    actions.add_parser("check", help="校验历史版本并重建检索索引")
    web = actions.add_parser("serve", help="启动知识首页、Markdown 编辑器和目录监听")
    web.add_argument("--port", type=int, default=17839)
    web.add_argument("--no-browser", action="store_true")
    actions.add_parser("scan", help="扫描 knowledge 目录并补充缺失的笔记 ID")
    watch = actions.add_parser("watch", help="前台监听文件变化，按 Ctrl+C 退出")
    watch.add_argument("--interval", type=float, default=1.0, help="轮询间隔（秒）")
    actions.add_parser("graph", help="输出最近一次成功扫描的节点、链接和待核对项")
    search = actions.add_parser("search", help="检索工作目录内的笔记")
    search.add_argument("text", help="检索词")


def _emit(data):
    print(dumps(data), flush=True)


def run(opts):
    try:
        from . import files
        from .sync import Workspace, initialize
    except ModuleNotFoundError as error:
        if error.name not in {"yaml", "markdown_it", "mdurl"}:
            raise
        raise Error("请先安装工作目录依赖，运行 python -m pip install -r requirements-workspace.txt") from error

    root = Path(opts.root).expanduser().resolve()
    if opts.action == "init":
        initialize(root)
        _emit({"knowledge": str(root / "knowledge")})
        return
    if opts.action == "demo":
        from .examples import create_demo
        _emit(create_demo(root))
        return
    ws = Workspace(root)
    if opts.action == "graph":
        _emit(ws.graph())
    elif opts.action == "search":
        _emit(ws.search(opts.text))
    else:
        from ..server import owner
        with owner(ws.store):
            if opts.action == "check":
                _emit(ws.store.verify())
            elif opts.action == "serve":
                from .web import serve
                serve(ws, opts.port, not opts.no_browser)
            elif opts.action == "scan":
                stamps = files.inventory(ws.folder)
                time.sleep(0.2)
                check(files.inventory(ws.folder) == stamps, "目录仍在变化，请稍后重试", 409)
                _emit(ws.scan(stamps))
            elif opts.action == "watch":
                check(math.isfinite(opts.interval) and 0.1 <= opts.interval <= 3600,
                      "轮询间隔应介于 0.1 和 3600 秒之间")
                try:
                    ws.watch(opts.interval, _emit)
                except KeyboardInterrupt:
                    return
