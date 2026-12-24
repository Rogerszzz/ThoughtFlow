"""Local 0.2 web entry. One writer for browser actions and stable external saves."""
from http.server import ThreadingHTTPServer
import json
import logging
import mimetypes
import os
import re
import shutil
import tempfile
from pathlib import Path
import threading
from urllib.parse import urlsplit
import webbrowser

from .. import VERSION
from ..server import Handler, MIME, WEB_HEADERS
from ..store import Error, atomic, check, dumps, uid
from . import backups, export, files, images, mcp_api, remote
from .oauth import Authorization
from .graph import Graph
from .mentor import Mentor
from .review import Reviews
from .trash import Trash

DIST = Path(__file__).resolve().parents[2] / "workspace-ui" / "dist"


class WorkspaceApp:
    def __init__(self, workspace):
        self.ws = workspace
        self.lock = threading.RLock()
        self.patch = None
        self.errors = {}
        self.positions = {}
        self.last_error = ""
        self.recent_file = self.ws.store.runtime / "workspace-recent.json"
        self.recent = []
        if self.recent_file.is_file():
            try:
                ids = json.loads(self.recent_file.read_bytes())
                if isinstance(ids, list):
                    self.recent = [x for x in ids if isinstance(x, str)][:50]
            except ValueError:
                logging.warning("最近阅读记录无法解析，已忽略")
        self.token = uid("ui")
        self.synced = None
        self.data = {"nodes": [], "edges": [], "issues": []}
        self.mentor = Mentor(self)
        self.graph = Graph(self)
        self.ws.on_change = self._changed
        self.reviews = Reviews(self)
        self.trash = Trash(self)
        self.authorization = Authorization(self.ws.store)
        self.gateway = mcp_api.Gateway(self)

    def _publish(self):
        if self.synced is None:
            self.graph.load()
        self.synced = self.ws.generation
        self.errors = self.ws.errors
        nodes = [record["node"] for record in self.ws.notes.values()]
        self.positions = {n["id"]: i for i, n in enumerate(nodes)}
        self.data = dict(self.data, nodes=nodes)
        self.graph.project()
        self.last_error = ""
        self.patch = None
        self.token = uid("ui")

    @staticmethod
    def brief(node):
        return {k: node[k] for k in ("id", "path", "modified", "rev")}

    def _changed(self, node):
        nodes = self.data["nodes"]
        oid = node["id"]
        if oid in self.positions:
            nodes[self.positions[oid]] = node
        else:
            self.positions[oid] = len(nodes)
            nodes.append(node)
        self.patch = self.token, self.brief(node)
        self.token = uid("ui")
        self.graph.stale = True

    def refresh(self):
        with self.lock:
            try:
                self.ws.sync()
                self._publish()
                self.reviews.recover()
            except (Error, OSError) as exc:
                self.last_error = str(exc)
                raise

    def _remember(self, oid):
        if self.recent[:1] == [oid]:
            return
        self.recent = [oid] + [x for x in self.recent if x != oid][:49]
        atomic(self.recent_file, dumps(self.recent).encode())

    def call(self, name, payload):
        check(isinstance(payload, dict), "请求格式无效", 422)
        if name.startswith("backup/"):
            return backups.handle(self.ws.store, name[7:], payload)
        if name.startswith("ai/"):
            return self.mentor.call(name, payload)
        with self.lock:
            if name.startswith("review/"):
                return self.reviews.call(name[7:], payload)
            if name.startswith("remote/"):
                return self.authorization.manage(name[7:], payload)
            if name.startswith("access/"):
                return self.gateway.manage(name[7:], payload)
            if name == "graph/start":
                return self.graph.start()
            if name == "graph/status":
                return self.graph.status()
            if name == "graph/settings":
                return self.graph.configure(payload)
            if name == "refresh":
                self.refresh()
            if name in {"state", "refresh"}:
                state = dict(token=self.token, recent=self.recent, error=self.last_error,
                             reviewToken=self.reviews.token, pending=self.reviews.pending, demo=self.gateway.demo)
                state.update(graphStatus=self.graph.status(), graphToken=self.graph.token,
                             errorCount=len(self.errors), errors=self.ws.problems()[:100])
                if payload.get("token") != self.token:
                    if self.patch and payload.get("token") == self.patch[0]:
                        state["patch"] = [self.patch[1]]
                    else:
                        state["catalog"] = [self.brief(node) for node in self.data["nodes"]]
                if payload.get("graphToken") != self.graph.token:
                    state["graph"] = dict(edges=self.data["edges"], issues=self.data["issues"])
                if payload.get("mentorToken") != self.mentor.token:
                    state["mentor"] = self.mentor.public()
                    state["mentorToken"] = self.mentor.token
                return state
            check(self.synced is not None, self.last_error or "请等待目录扫描", 409)
            if name.startswith("trash/"):
                return self.trash.call(name[6:], payload)
            if name == "images/upload":
                return images.upload(self.ws.folder, payload)
            if name == "search":
                text = payload.get("text")
                check(isinstance(text, str) and 0 < len(text.strip()) <= 150, "检索词无效")
                return self.ws.search(text)
            oid = payload.get("id")
            if name in {"read", "save"}:
                check(isinstance(oid, str) and oid.startswith("nt_"), "笔记 ID 无效")
            if name == "read":
                note = self.ws.read_note(oid, latest=True)
                if payload.get("visit") is True:
                    self._remember(oid)
                return note
            if name in {"save", "create"}:
                body = payload.get("body")
                check(isinstance(body, str) and "\0" not in body, "正文无效")
                check(len(body.encode()) <= files.MAX_BYTES, "笔记超过 16 MiB", 413)
                if name == "save":
                    base = payload.get("base")
                    check(type(base) is int and base > 0, "请提供正在编辑的版本")
                    note = self.ws.save_note(oid, base=base, body=body)
                else:
                    note = self.ws.create_note(payload.get("path"), body)
                self._remember(note["id"])
                return note
            raise Error("工作区接口不存在", 404)


class WorkspaceHandler(Handler):
    web_headers = {**WEB_HEADERS, "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "font-src 'self' data:; img-src 'self' data: blob:; connect-src 'self'; "
        "frame-ancestors 'none'; form-action 'none'; base-uri 'none'; object-src 'none'")}

    def send_image(self, name):
        raw = images.read(self.server.app.ws.folder, name)
        self.reply(200, raw, images.MIME[name.rsplit(".", 1)[1]],
                   {"Cross-Origin-Resource-Policy": "same-origin"})

    def send_export(self, oid):
        check(isinstance(oid, str) and re.fullmatch(r"nt_[0-9a-f]{32}", oid),
              "笔记 ID 无效", 422)
        # Finish validation before replying so a missing image yields a clear
        # HTTP error instead of a partial archive. Keep large ZIPs off the heap.
        with tempfile.TemporaryFile() as output:
            disposition = export.write_zip(self.server.app, oid, output)
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(output.tell()))
            self.send_header("Content-Disposition", disposition)
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            for name, value in self.web_headers.items():
                self.send_header(name, value)
            self.end_headers()
            output.seek(0)
            shutil.copyfileobj(output, self.wfile)

    def post_route(self):
        if self.path == "/mcp":
            return mcp_api.respond(self)
        # Proxied workspaces may restrict every /v2/ request to same-origin JSON POST.
        if self.path in ("/v2/images/read", "/v2/export"):
            payload = self.read_web_request()
            field = "name" if self.path == "/v2/images/read" else "id"
            check(isinstance(payload, dict) and set(payload) == {field}, "请求格式无效", 422)
            if field == "name":
                return self.send_image(payload["name"])
            return self.send_export(payload["id"])
        return super().post_route()

    def get_route(self):
        if self.path == "/mcp":
            return mcp_api.respond(self)
        if self.path.startswith("/v2/images/"):
            return self.send_image(self.path.removeprefix("/v2/images/"))
        download = re.fullmatch(r"/v2/export/(nt_[0-9a-f]{32})[.]zip", self.path)
        if download:
            return self.send_export(download[1])
        # Never serve knowledge/ as a static directory.
        key = urlsplit(self.path).path.lstrip("/") or "index.html"
        if key == "healthz":
            app = self.server.app
            with app.lock:
                ready = app.synced is not None and not app.last_error
            self.reply(200 if ready else 503, dict(ok=ready, pid=os.getpid(), version=VERSION))
            return
        check(key in self.server.assets, "页面不存在", 404)
        file = self.server.assets[key]
        check(file.resolve() == file and file.is_file(), "页面不存在", 404)
        mime = MIME.get(file.suffix, mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        self.reply(200, file.read_bytes(), mime)


class WorkspaceServer(ThreadingHTTPServer):
    daemon_threads = False

    def server_close(self):
        super().server_close()
        if hasattr(self, "app"):
            # Keep the single-writer lock until background publications have drained.
            for worker in (self.app.graph.worker, self.app.mentor.worker):
                if worker and worker.is_alive():
                    worker.join()

    def service_actions(self):
        try:
            self.app.graph.tick()
        except (Error, OSError, ValueError):
            logging.warning("图谱计划无法执行，请检查运行目录")
        try:
            self.app.mentor.tick()
        except (Error, OSError, ValueError):
            logging.warning("导师计划无法执行，请检查运行目录")


def make_server(workspace, port, dist=DIST):
    dist = dist.resolve()
    assets = {p.relative_to(dist).as_posix(): p for p in dist.rglob("*")
              if p.is_file() and p.resolve() == p}
    check({"index.html", "app.js", "app.css", "vendor/vditor.js", "vendor/lute.js"} <= assets.keys(),
          "请在 workspace-ui 中运行 npm ci 和 npm run build 后重试")
    server = WorkspaceServer(("127.0.0.1", port), WorkspaceHandler)
    try:
        server.host = f"127.0.0.1:{server.server_port}"
        server.assets = assets
        server.app = WorkspaceApp(workspace)
        try:
            server.app.refresh()
        except (Error, OSError) as exc:
            server.app.last_error = str(exc)
        return server
    except BaseException:
        server.server_close()
        raise


def serve(workspace, port, launch):
    check(0 <= port <= 65535, "端口超出范围")
    with make_server(workspace, port) as server, remote.listener(server.app) as upstream:
        url = f"http://{server.host}/"
        print("ThoughtFlow · Markdown 工作区", workspace.folder, flush=True)
        print("本机单人开发模式，按 Ctrl+C 退出", flush=True)
        if upstream:
            print(f"MCP 代理上游 · 127.0.0.1:{upstream.server_port}", flush=True)
        print(url, flush=True)
        if launch:
            webbrowser.open(url)
        try:
            server.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            pass
