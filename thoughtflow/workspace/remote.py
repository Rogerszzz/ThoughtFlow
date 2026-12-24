"""Only the dedicated loopback HTTP upstream for an HTTPS reverse proxy.

This is a sibling of WorkspaceHandler: no dashboard, owner API or static file
handler is inherited. Never derive the issuer or callback from forwarding data.
"""
from contextlib import contextmanager
from html import escape
from http.server import ThreadingHTTPServer
import json
import threading
from urllib.parse import parse_qsl

from ..server import Handler, WEB_HEADERS
from ..store import check, dumps
from . import mcp_api
from .oauth import OAuthError, require

RESOURCE = "/.well-known/oauth-protected-resource"
ISSUER = "/.well-known/oauth-authorization-server"
AUTHORIZE = "/oauth/authorize"
SCOPE_LABELS = {"notes": "读取全库笔记及引用", "submit": "提交草稿，由你另行审核",
                "memory": "读取全部已确认的个人记忆"}


def consent_page(request, entry):
    capabilities = "".join(f"<li>{SCOPE_LABELS[key]}</li>" for key in entry["scopes"])
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>授权连接 · ThoughtFlow</title>
<style>
*{{box-sizing:border-box}}body{{margin:auto;padding:5vh 16px;background:#f1f6f4;color:#183530;
font:16px/1.7 system-ui,sans-serif}}main{{background:white;border:1px solid #dae6e1;border-radius:18px;
margin:auto;max-width:530px;padding:clamp(18px,5vw,32px)}}h1{{font-size:23px;margin:8px 0}}
b{{color:#12745e}}p,small{{font-size:14px;color:#50635e}}code{{display:block;
background:#edf6f3;padding:10px;border-radius:8px}}code,h1{{overflow-wrap:anywhere}}
input,button{{border:1px solid #b7ceca;border-radius:8px;padding:12px;font:inherit}}
input{{width:100%;margin:8px 0 18px}}button{{cursor:pointer;background:#fff;color:inherit}}
button[value=allow]{{background:#126850;color:white;float:right}}</style>
<main><b>ThoughtFlow</b><h1>授权给 <bdi>{escape(entry["name"])}</bdi>？</h1>
<p>名称由客户端提供。请核对这是你刚发起的连接，并确认回调地址属于该客户端。</p>
<code>{escape(entry["uri"])}</code>
<p>最多请求以下权限。实际授权以你在工作台勾选的范围和本次请求的交集为准。</p>
<ul>{capabilities}</ul>
<p>在可信的本机工作台打开「系统设置 → MCP 接入 → 配置配对」，选中相同的回调地址和权限，生成配对码。仅在本页输入，不要发给 AI。</p>
<form method="post" action="/oauth/authorize">
<input type="hidden" name="request" value="{escape(request)}">
<label>一次性配对码<input type="password" required name="code" maxlength="80"
 placeholder="5 分钟内有效" autocapitalize="off" autocomplete="one-time-code"></label>
<button type="submit" name="decision" value="allow">确认授权</button>
<button type="submit" name="decision" value="deny" formnovalidate>拒绝</button>
</form></main></html>""".encode()


def fields(raw):
    pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True, max_num_fields=32, errors="strict")
    require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


class RemoteHandler(Handler):
    server_version = "ThoughtFlow"
    sys_version = ""
    timeout = 15
    web_headers = {**WEB_HEADERS, "Referrer-Policy": "origin", "X-Frame-Options": "DENY",
                   "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
                   "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"}

    def check_host(self):
        self.auth = self.server.app.authorization
        check(self.headers.get_all("Host") == [self.auth.origin[8:]] and
              self.headers.get_all("X-Forwarded-Proto") == ["https"], "需要匹配的 HTTPS 代理", 403)
        origin = self.headers.get_all("Origin")
        check(not origin or origin == [self.auth.origin], "来源不匹配", 403)

    def get_route(self):
        if self.path == "/mcp":
            return mcp_api.respond(self, self.auth)
        if self.path in (RESOURCE, RESOURCE + "/mcp", ISSUER):
            return self.reply(200, self.auth.metadata(self.path != ISSUER))
        check(self.path.startswith(AUTHORIZE + "?"), "页面不存在", 404)
        self.oauth_request()

    def post_route(self):
        if self.path == "/mcp":
            return mcp_api.respond(self, self.auth)
        check(self.path in (AUTHORIZE, "/oauth/register", "/oauth/token", "/oauth/revoke"),
              "接口不存在", 404)
        if self.path == AUTHORIZE:
            check(self.headers.get_all("Origin") == [self.auth.origin], "请从授权页确认", 403)
        self.oauth_request()

    def payload(self):
        if self.command == "GET":
            return fields(self.path.partition("?")[2])
        require(not self.headers.get_all("Transfer-Encoding") and
                len(self.headers.get_all("Content-Length", [])) == 1 and
                len(self.headers.get_all("Content-Type", [])) == 1)
        size = int(self.headers["Content-Length"])
        require(0 < size <= 16384)
        media = self.headers.get_content_type()
        raw = self.rfile.read(size).decode("utf8")
        if self.path == "/oauth/register":
            require(media == "application/json")
            p = json.loads(raw)
            require(isinstance(p, dict))
            dumps(p).encode("utf8")
            return p
        require(media == "application/x-www-form-urlencoded")
        return fields(raw)

    def oauth_request(self):
        try:
            p = self.payload()  # Never wait for a client or send a response while holding the workspace lock.
            require(len(self.headers.get_all("Authorization", [])) <= 1)
            auth = self.headers.get("Authorization")
            with self.server.app.lock:
                if self.command == "GET":
                    request, entry = self.auth.begin(p)
                    response = (200, consent_page(request, entry), "text/html; charset=utf-8")
                elif self.path == AUTHORIZE:
                    response = (303, b"", "text/plain", {"Location": self.auth.consent(p)})
                elif self.path == "/oauth/register":
                    response = (201, self.auth.register(p))
                elif self.path == "/oauth/token":
                    response = (200, self.auth.exchange(p, auth))
                else:
                    self.auth.revoke(p, auth)
                    response = (200, {})
        except OAuthError as e:
            if self.path == AUTHORIZE:
                return self.reply(e.status, "授权未完成。请从客户端重新发起连接，核对回调、权限和配对码。".encode(),
                                  "text/plain; charset=utf-8")
            extra = {"WWW-Authenticate": 'Basic realm="ThoughtFlow"'} if e.status == 401 else None
            return self.reply(e.status, dict(error=e.reason), extra=extra)
        except (ValueError, TypeError, AttributeError, RecursionError):
            return self.reply(400, dict(error="invalid_request"))
        self.reply(*response)


class RemoteServer(ThreadingHTTPServer):
    daemon_threads = False
    request_queue_size = 32

    def __init__(self, app):
        self.app = app
        self.slots = threading.BoundedSemaphore(32)
        super().__init__(("127.0.0.1", app.authorization.config["port"]), RemoteHandler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


@contextmanager
def listener(app):
    if not app.authorization.site:
        yield None
        return
    with RemoteServer(app) as server:
        worker = threading.Thread(target=server.serve_forever, args=(0.1,), name="remote-mcp")
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()
