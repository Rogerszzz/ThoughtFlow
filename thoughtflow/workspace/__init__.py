"""Local Markdown, graph, examples and the optional web interface."""
from pathlib import Path

from ..store import Error, dumps


def add_commands(sub):
    parser = sub.add_parser("workspace", help="管理本机 Markdown 知识库")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("init", help="在新的测试目录创建知识库")
    actions.add_parser("demo", help="在新工作区创建可编辑的示例笔记")
    actions.add_parser("check", help="从 Markdown 重建检索索引")
    web = actions.add_parser("serve", help="启动知识首页、Markdown 编辑器和按需同步")
    web.add_argument("--port", type=int, default=17839)
    web.add_argument("--no-browser", action="store_true")
    actions.add_parser("scan", help="同步目录并重新生成原文引用图谱")
    actions.add_parser("sync", help="仅同步正文和索引")
    actions.add_parser("graph", help="输出最近一次成功扫描的节点、链接和待核对项")
    search = actions.add_parser("search", help="检索工作目录内的笔记")
    search.add_argument("text", help="检索词")


def _emit(data):
    print(dumps(data), flush=True)


def run(opts):
    try:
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
                _emit(ws.sync(rebuild=True, write_ids=False))
            elif opts.action == "serve":
                from .web import serve
                serve(ws, opts.port, not opts.no_browser)
            elif opts.action == "scan":
                _emit(ws.scan())
            elif opts.action == "sync":
                _emit(ws.sync())
