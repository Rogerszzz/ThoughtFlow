"""Single-owner OAuth for the optional MCP endpoint. No ambient browser authority."""
import base64
import binascii
import html
import hmac
import re
import secrets
import time
from urllib.parse import unquote, urlencode

from mcp.server.auth.handlers.authorize import AuthorizationHandler
from mcp.server.auth.handlers.register import RegistrationHandler
from mcp.server.auth.handlers.token import TokenHandler
from mcp.server.auth.middleware.client_auth import AuthenticationError
from mcp.server.auth.provider import (AccessToken, AuthorizationCode, AuthorizeError, RefreshToken,
                                      RegistrationError, TokenError, construct_redirect_uri)
from mcp.server.auth.routes import build_metadata
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyHttpUrl
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.routing import Route

from .bridge import remote_client
from .store import digest, Error

SCOPE = 'thoughtflow'
# Only these callback destinations may use public dynamic registration.
CALLBACK = re.compile(r'https://chatgpt\.com/(?:connector/oauth/[A-Za-z0-9_-]{1,160}|connector_platform_oauth_redirect)')
METHODS = ['client_secret_post', 'client_secret_basic', 'none']
NO_STORE = {'Cache-Control': 'no-store', 'Referrer-Policy': 'same-origin'}


def key(value):
    return digest(value.encode())


def invalid():
    return JSONResponse({'error': 'invalid_request'}, status_code=400, headers=NO_STORE)


def basic_credentials(header):
    try:
        name, secret = base64.b64decode(header[6:], validate=True).decode().split(':', 1)
    except (binascii.Error, ValueError):
        raise AuthenticationError('Invalid client credentials') from None
    return unquote(name), unquote(secret)


class Provider:
    """The SDK handles protocol validation and PKCE. Store only digests of credentials."""
    def __init__(self, store, origin):
        self.store = store
        self.origin = origin
        self.resource = origin + '/mcp'
        # One process. In-flight browser approvals and codes expire on restart.
        self.pending = {}
        self.codes = {}

    def routes(self):
        options = ClientRegistrationOptions(enabled=True, valid_scopes=[SCOPE], default_scopes=[SCOPE])
        metadata = build_metadata(AnyHttpUrl(self.origin), None, options, RevocationOptions())
        metadata.token_endpoint_auth_methods_supported = METHODS
        async def discovery(request):
            return JSONResponse(metadata.model_dump(mode='json', exclude_none=True))

        async def register(request):
            try:
                return await RegistrationHandler(self, options=options).handle(request)
            except (ValueError, RecursionError):
                return invalid()

        async def authorize(request):
            params = request.query_params
            if len(params) != len(params.multi_items()) or params.get('code_challenge_method') != 'S256':
                return invalid()
            return await AuthorizationHandler(self).handle(request)

        async def exchange(request):
            form = await request.form()
            if (len(form) != len(form.multi_items()) or form.get('resource') != self.resource or
                    (form.get('grant_type') == 'authorization_code' and not
                     re.fullmatch(r'[A-Za-z0-9._~-]{43,128}', form.get('code_verifier', '')))):
                return invalid()
            # Some Basic clients send the ID solely in the header. The SDK's
            # token request model also needs it in the decoded form.
            header = request.headers.get('authorization', '')
            if 'client_id' not in form and header.lower().startswith('basic '):
                try:
                    client_id, _ = basic_credentials(header)
                except AuthenticationError:
                    return invalid()
                body = urlencode({**form, 'client_id': client_id}).encode()
                async def receive():
                    return {'type': 'http.request', 'body': body, 'more_body': False}
                request = Request(request.scope, receive)
            return await TokenHandler(self, self).handle(request)

        return [Route('/.well-known/oauth-authorization-server', discovery),
                Route('/register', register, methods=['POST']),
                Route('/authorize', authorize), Route('/token', exchange, methods=['POST']),
                Route('/consent', self.consent, methods=['GET', 'POST'])]

    def transaction(self, fn, *args):
        with self.store.tx() as s:
            return fn(s, *args)

    async def db(self, fn, *args):
        return await run_in_threadpool(self.transaction, fn, *args)

    async def register_client(self, client_info):
        redirects = client_info.redirect_uris or []
        if len(redirects) != 1 or not CALLBACK.fullmatch(str(redirects[0])):
            raise RegistrationError('invalid_redirect_uri', 'Unsupported callback')
        if client_info.token_endpoint_auth_method not in METHODS or client_info.scope != SCOPE:
            raise RegistrationError('invalid_client_metadata')
        record = client_info.model_copy()
        if record.client_secret:
            record.client_secret = key(record.client_secret)
        def save(s):
            # Expire unused registrations only. Never evict an active connection.
            s.db.execute('DELETE FROM oauth_sessions WHERE refresh_until<=?', (time.time(),))
            s.db.execute('DELETE FROM oauth_apps WHERE issued<? AND id NOT IN (SELECT app FROM oauth_sessions)',
                         (time.time()-86400,))
            if s.one('SELECT count(*) FROM oauth_apps')[0] >= 256:
                return False
            s.db.execute('INSERT INTO oauth_apps VALUES(?,?,?,?)',
                         (record.client_id, self.resource, record.model_dump_json(), int(time.time())))
            return True
        if not await self.db(save):
            raise RegistrationError('invalid_client_metadata', 'Registration limit reached')

    async def get_client(self, client_id):
        row = await self.db(lambda s: s.one('SELECT metadata FROM oauth_apps WHERE id=? AND resource=?',
                                           (client_id, self.resource)))
        return OAuthClientInformationFull.model_validate_json(row[0]) if row else None

    async def authenticate_request(self, request):
        """SDK token handler hook. Never persist an OAuth registration secret in plaintext."""
        form = await request.form()
        app = await self.get_client(form.get('client_id', ''))
        fail = AuthenticationError('Invalid client credentials')
        if not app:
            raise fail
        method = app.token_endpoint_auth_method
        header = request.headers.get('authorization', '')
        secret = form.get('client_secret', '')
        if method == 'client_secret_basic':
            if secret or not header.lower().startswith('basic '):
                raise fail
            name, secret = basic_credentials(header)
            if name != app.client_id:
                raise fail
        elif header:
            raise fail
        if method == 'none':
            if secret:
                raise fail
        elif not secret or not hmac.compare_digest(key(secret), app.client_secret):
            raise fail
        return app

    async def authorize(self, client, params):
        if (params.resource != self.resource or not params.redirect_uri_provided_explicitly or
                not re.fullmatch('[a-zA-Z0-9_-]{43}', params.code_challenge) or
                params.scopes not in (None, [SCOPE])):
            raise AuthorizeError('invalid_request')
        now = time.time()
        self.pending = {k:v for k,v in self.pending.items() if v[0] > now}
        if len(self.pending) >= 128:
            raise AuthorizeError('temporarily_unavailable')
        nonce = secrets.token_urlsafe(32)
        self.pending[nonce] = (now+600, client.client_id, params)
        return self.origin + '/consent?request=' + nonce

    async def consent(self, request):
        nonce = request.query_params.get('request', '')
        flow = self.pending.get(nonce)
        if not flow or flow[0] <= time.time():
            return invalid()
        _, app, params = flow
        redirect = str(params.redirect_uri)
        if request.method == 'GET':
            headers = {**NO_STORE, 'Content-Security-Policy':
                       "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"}
            return HTMLResponse(f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>授权接入 · ThoughtFlow</title>
<style>body{{max-width:32rem;margin:10vh auto;padding:1.5rem;font:16px/1.7 system-ui;color:#21393d}}
small{{overflow-wrap:anywhere}}input,button{{font:inherit;padding:.6rem;border:1px solid #8aa;border-radius:.4rem}}
input{{display:block;width:92%;margin:.5rem 0 1rem}}button{{background:#175c53;color:white}}</style>
<strong>ThoughtFlow</strong><h1>允许 ChatGPT 接入？</h1>
<p>仅在你刚刚发起连接时继续。请核对回调地址和客户端。该连接可提交讨论草稿，
并按所选客户端的权限读取已授权版本。重新配对将替换它的旧连接。</p>
<small>{html.escape(redirect)}</small>
<form method="post"><label>在工作台的“设置与接入”获取 OAuth 配对码
<input name="pair" type="password" autocomplete="off" maxlength="64" required></label>
<button>同意并返回 ChatGPT</button></form><p>取消请关闭此页。请勿输入密码或客户端令牌。</p></html>""", headers=headers)
        if request.headers.get('origin') != self.origin:
            return invalid()
        pair = (await request.form()).get('pair', '')
        if not self.pending.pop(nonce, None):
            return invalid()
        def consume(s):
            return s.one('''UPDATE remote_clients SET pair_hash=NULL,pair_until=NULL
                            WHERE pair_hash=? AND pair_until>? AND resource=? RETURNING client''',
                         (key(pair), time.time(), self.resource))
        row = await self.db(consume)
        if not row:
            return HTMLResponse('配对码无效或已过期。请重新发起连接。', status_code=403, headers=NO_STORE)
        code = secrets.token_urlsafe(32)
        self.codes = {k:v for k,v in self.codes.items() if v.expires_at > time.time()}
        self.codes[code] = AuthorizationCode(code=code, client_id=app, subject=row[0], expires_at=time.time()+90,
            redirect_uri=params.redirect_uri, redirect_uri_provided_explicitly=True, scopes=[SCOPE],
            code_challenge=params.code_challenge, resource=self.resource)
        return RedirectResponse(construct_redirect_uri(redirect, code=code, state=params.state),
                                status_code=303, headers=NO_STORE)

    async def load_authorization_code(self, client, authorization_code):
        return self.codes.pop(authorization_code, None)

    async def exchange_authorization_code(self, client, authorization_code):
        return await self.issue(authorization_code.subject, client.client_id)

    async def load_refresh_token(self, client, refresh_token):
        row = await self.db(lambda s: s.one('SELECT client,refresh_until FROM oauth_sessions '
            'WHERE app=? AND refresh_hash=?', (client.client_id, key(refresh_token))))
        if row:
            return RefreshToken(token=refresh_token, subject=row[0], expires_at=row[1],
                                scopes=[SCOPE], client_id=client.client_id)

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        return await self.issue(refresh_token.subject, client.client_id, key(refresh_token.token))

    async def issue(self, cid, app, old_hash=None):
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        now = int(time.time())
        def rotate(s):
            if not s.one('SELECT 1 FROM remote_clients WHERE client=? AND resource=?', (cid,self.resource)):
                return False
            if old_hash and not s.db.execute('DELETE FROM oauth_sessions WHERE client=? AND app=? '
                     'AND refresh_hash=? AND refresh_until>?', (cid, app, old_hash, now)).rowcount:
                return False
            s.db.execute('INSERT OR REPLACE INTO oauth_sessions VALUES(?,?,?,?,?,?)',
                         (cid, app, key(access), now+3600, key(refresh), now+30*86400))
            return True
        if not await self.db(rotate):
            raise TokenError('invalid_grant')
        return OAuthToken(access_token=access, expires_in=3600, refresh_token=refresh, scope=SCOPE)

    async def verify_token(self, token):
        try:
            c = await self.db(remote_client, token, self.resource)
        except Error:
            return None
        return AccessToken(token=token, subject=c['id'], client_id=c['app'] or c['id'],
                           expires_at=c['access_until'], resource=self.resource, scopes=[SCOPE])
