"""Local 0.2 web entry. One writer for browser actions and stable external saves."""
from http.server import ThreadingHTTPServer
import json
import logging
import mimetypes
import os
from pathlib import Path
import threading
import time
from urllib.parse import urlsplit
import webbrowser

from .. import VERSION
from ..server import Handler, MIME, WEB_HEADERS
from ..store import Error, atomic, check, dumps, uid
from . import files, mcp_api, remote
from .oauth import Authorization
from .mentor import Mentor
from .review import Reviews

DIST = Path(__file__).resolve().parents[2] / "workspace-ui" / "dist"


class WorkspaceApp:
    def __init__(self, workspace):
        self.ws = workspace
        self.lock = threading.RLock()
        self.last_seen = self.next_poll = None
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
        self.reviews = Reviews(self)
        self.authorization = Authorization(self.ws.store)
        self.gateway = mcp_api.Gateway(self)

    def _publish(self):
        report = self.ws.graph()
        self.synced = self.ws.indexed_stamps
        for node in report["nodes"]:
            node["modified"] = self.synced[node["path"]][3] // 1_000_000
        self.data = report
        self.last_error = ""
        self.token = uid("ui")

    def _scan(self, stamps):
        try:
            self.ws.scan(stamps)
            self._publish()
        except (Error, OSError) as exc:
            self.last_error = str(exc)
            self.synced = self.last_seen = None
            raise

    def refresh(self):
        with self.lock:
            stamps = files.inventory(self.ws.folder)
            time.sleep(0.2)
            check(stamps == files.inventory(self.ws.folder), "目录仍在变化，请稍后再试", 409)
            self._scan(stamps)

    def poll(self):
        """Called by the HTTP loop, even when all browser tabs are closed."""
        now = time.monotonic()
        if self.next_poll and now < self.next_poll:
            return
        self.next_poll = now + 0.75
        with self.lock:
            try:
                stamps = files.inventory(self.ws.folder)
                if stamps != self.synced and stamps == self.last_seen:
                    self._scan(stamps)
                self.last_seen = stamps
            except (Error, OSError) as exc:
                self.last_error = str(exc)
                self.synced = self.last_seen = None

    def _remember(self, oid):
        if self.recent[:1] == [oid]:
            return
        self.recent = [oid] + [x for x in self.recent if x != oid][:49]
        atomic(self.recent_file, dumps(self.recent).encode())

    def call(self, name, payload):
        check(isinstance(payload, dict), "请求格式无效", 422)
        if name.startswith("ai/"):
            return self.mentor.call(name, payload)
        with self.lock:
            if name.startswith("review/"):
                return self.reviews.call(name[7:], payload)
            if name.startswith("remote/"):
                return self.authorization.manage(name[7:], payload)
            if name.startswith("access/"):
                return self.gateway.manage(name[7:], payload)
            if name == "refresh":
                self.refresh()
            if name in {"state", "refresh"}:
                state = dict(token=self.token, recent=self.recent, error=self.last_error,
                             reviewToken=self.reviews.token, pending=self.reviews.pending, demo=self.gateway.demo)
                if payload.get("token") != self.token:
                    state["graph"] = self.data
                if payload.get("mentorToken") != self.mentor.token:
                    state["mentor"] = self.mentor.public()
                    state["mentorToken"] = self.mentor.token
                return state
            check(self.synced is not None, self.last_error or "请等待目录扫描", 409)
            if name == "search":
                text = payload.get("text")
                check(isinstance(text, str) and 0 < len(text.strip()) <= 150, "检索词无效")
                return self.ws.search(text)
            oid = payload.get("id")
            if name in {"read", "save"}:
                check(isinstance(oid, str) and oid.startswith("nt_"), "笔记 ID 无效")
            if name == "read":
                note = self.ws.read_note(oid)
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
                self._publish()
                self._remember(note["id"])
                return note
            raise Error("工作区接口不存在", 404)


class WorkspaceHandler(Handler):
    web_headers = {**WEB_HEADERS, "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "font-src 'self' data:; img-src 'self' data: blob:; connect-src 'self'; "
        "frame-ancestors 'none'; form-action 'none'; base-uri 'none'; object-src 'none'")}

    def post_route(self):
        if self.path == "/mcp":
            return mcp_api.respond(self)
        return super().post_route()

    def get_route(self):
        if self.path == "/mcp":
            return mcp_api.respond(self)
        # The static root contains only build products. Never serve knowledge/
        # or the API's working directory, even via encoded paths or symlinks.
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

    def service_actions(self):
        self.app.poll()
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
            # Show invalid Markdown/duplicate IDs in the UI so fixing the files
            # in VS Code recovers the same session without restarting.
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
