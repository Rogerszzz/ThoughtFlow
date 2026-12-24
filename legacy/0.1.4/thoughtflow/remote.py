"""Optional Streamable HTTP. Two distinct virtual hosts on one loopback socket."""
import contextlib
import json
import logging
import socket
from urllib.parse import urlsplit

import uvicorn
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from . import bridge
from .app import Application
from .oauth import Provider, SCOPE
from .server import check_post, web_get, WEB_HEADERS
from .store import Error, check

audit = logging.getLogger('thoughtflow.mcp')
audit.setLevel(logging.INFO)


def transport(store, origin, authority):
    provider = Provider(store, origin)
    security = TransportSecuritySettings(enable_dns_rebinding_protection=True,
        allowed_hosts=[authority], allowed_origins=[origin])
    server = FastMCP('ThoughtFlow', stateless_http=True, json_response=True, log_level='WARNING',
        max_request_body_size=524288, transport_security=security, token_verifier=provider,
        auth=AuthSettings(issuer_url=origin, resource_server_url=provider.resource, required_scopes=[SCOPE]))

    def invoke(name, **args):
        auth = get_access_token()
        check(auth and auth.resource == provider.resource, '需要客户端令牌', 403)
        result = 'failed'
        try:
            data = bridge.call(store, auth.token, name, args, resource=provider.resource)
            result = 'ok'
            return data
        except Error as exc:
            raise ValueError(str(exc)) from None
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError):
            raise ValueError('工具参数格式错误') from None
        except Exception:
            raise ValueError('工具调用失败，请检查服务状态') from None
        finally:
            audit.info('client=%s tool=%s result=%s', auth.subject, name, result)

    bridge.register_tools(server, invoke, meta={'securitySchemes':[{'type':'oauth2','scopes':[SCOPE]}]})
    app = server.streamable_http_app()
    app.router.redirect_slashes = False
    app.routes.extend(provider.routes())
    return app


class Gateway:
    def __init__(self, app, host, origin):
        try:
            parsed = urlsplit(origin)
            valid = (parsed.scheme=='https' and parsed.hostname and parsed.username is None and
                     parsed.password is None and parsed.port != 0 and
                     str(AnyHttpUrl(origin)) == origin+'/')
        except ValueError:
            valid = False
        check(valid, '请只填写规范的 HTTPS 来源，末尾不加斜杠或路径')
        self.host = host
        self.authority = parsed.netloc
        check(self.authority != host, '远程入口不能与回环地址相同')
        self.origin = origin
        self.app = app
        self.mcp = transport(app.store, origin, self.authority)

    async def workspace(self, request):
        path = request.scope['raw_path'].decode('ascii')
        try:
            if request.method == 'GET':
                raw, mime = await run_in_threadpool(web_get, path)
                return Response(raw, media_type=mime, headers=WEB_HEADERS)
            check(request.method == 'POST', '方法不可用', 405)
            size = check_post(path, request.headers, ('http://'+self.host, self.origin))
            body = await request.body()
            check(len(body)==size, '请求长度错误')
            result = await run_in_threadpool(self.app.call, path[4:], json.loads(body))
            return JSONResponse(result, headers=WEB_HEADERS)
        except Error as exc:
            return JSONResponse({'error':str(exc)}, exc.status, headers=WEB_HEADERS)
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):
            return JSONResponse({'error':'请求格式不正确，请检查输入项'}, 422, headers=WEB_HEADERS)
        except Exception:
            logging.exception('本机服务错误')
            return JSONResponse({'error':'本机操作失败'}, 500, headers=WEB_HEADERS)

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            return await self.mcp(scope, receive, send)
        request = Request(scope, receive)
        headers = request.headers
        hosts = headers.getlist('host')
        path = scope['path']
        if any(len(headers.getlist(h)) > 1 for h in ('authorization','origin','content-length')):
            response = Response(status_code=400)
        elif hosts == [self.host]:
            response = await self.workspace(request)
        elif hosts != [self.authority] or headers.get('origin', self.origin) != self.origin:
            response = Response(status_code=403)
        elif path == '/mcp' and scope['query_string']:
            response = Response(status_code=400)
        elif path != '/mcp' and request.method == 'POST' and (
            not headers.get('content-length','').isdigit() or len(headers['content-length']) > 5 or
            int(headers['content-length']) > 16384
        ):
            response = Response(status_code=413)
        elif path in ('/consent','/token','/register') and request.method=='POST' and (
            headers.get('content-type','').split(';')[0].strip().lower() !=
            ('application/json' if path=='/register' else 'application/x-www-form-urlencoded')
        ):
            response = Response(status_code=415)
        else:
            return await self.mcp(scope, receive, send)
        await response(scope, receive, send)


@contextlib.contextmanager
def remote_server(store, port, origin):
    # Bind once so ephemeral ports, the local Host check and CLI status all agree.
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(('127.0.0.1', port))
        sock.setblocking(False)
        host = '127.0.0.1:' + str(sock.getsockname()[1])
        gateway = Gateway(Application(store), host, origin)
        config = uvicorn.Config(gateway, proxy_headers=False, access_log=False, ws='none',
                                server_header=False, log_level='warning', lifespan='on',
                                limit_concurrency=64, timeout_graceful_shutdown=5)
        server = uvicorn.Server(config)
        gateway.serve_forever = lambda: server.run(sockets=[sock])
        yield gateway
