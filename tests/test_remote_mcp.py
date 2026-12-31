"""Single-user remote authorization on temporary vaults, no public service."""
import base64
import hashlib
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from scripts.copy_workspace import copy_workspace
from scripts.mcp_bridge import file_token
from thoughtflow.store import Error
from thoughtflow.server import owner
from thoughtflow.workspace import remote_config
from thoughtflow.workspace.oauth import Authorization, OAuthError, ACCESS_SECONDS, GRANT_SECONDS
from thoughtflow.workspace.remote import listener
from thoughtflow.workspace.sync import Workspace, initialize
from thoughtflow.workspace.web import WorkspaceApp

ORIGIN = "https://mcp.example.com"
REDIRECT = "http://127.0.0.1:35432/callback"
OTHER = "https://chatgpt.com/connector_platform_oauth_redirect"
VERIFIER = "A" * 60
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
RESOURCE = ORIGIN + "/mcp"
FORM = "application/x-www-form-urlencoded"


class RemoteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "book"
        initialize(self.root)
        self.ws = Workspace(self.root)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.config = remote_config.configure(self.ws.store, ORIGIN, self.port, [REDIRECT, OTHER])
        self.app = WorkspaceApp(self.ws)
        self.ws.scan()
        self.app._publish()
        self.auth = self.app.authorization
        self.client = self.register()["client_id"]

    def register(self, method="none"):
        return self.auth.register(dict(client_name="学习助手", token_endpoint_auth_method=method,
                                       redirect_uris=[REDIRECT]))

    def authorize(self, **overrides):
        return dict(dict(response_type="code", client_id=self.client, state="abc+==&中文",
                         code_challenge=CHALLENGE, code_challenge_method="S256",
                         resource=RESOURCE, redirect_uri=REDIRECT, scope="notes submit memory"), **overrides)

    def pair(self, uri=REDIRECT, scopes=("notes", "submit")):
        return self.app.call("remote/pair", dict(redirect_uri=uri, scopes=list(scopes)))["code"]

    def consent(self, **changes):
        request, _ = self.auth.begin(self.authorize(**changes))
        result = self.auth.consent(dict(request=request, code=self.pair(), decision="allow"))
        url = urlsplit(result)
        self.assertTrue(result.startswith(REDIRECT + "?"))
        params = parse_qs(url.query)
        self.assertEqual(params["state"], ["abc+==&中文"])
        self.assertEqual(params["iss"], [ORIGIN])
        return params["code"][0]

    def exchange(self, code, **changes):
        return dict(dict(grant_type="authorization_code", client_id=self.client, code_verifier=VERIFIER,
                         code=code, resource=RESOURCE, redirect_uri=REDIRECT), **changes)

    def issue(self):
        return self.auth.exchange(self.exchange(self.consent()), None)

    def post(self, url, data=None, *, headers=None, method="POST", media=FORM):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            body = (json.dumps(data).encode() if media == "application/json" else urlencode(data or {}).encode())
            connection.request(method, url, body=body, headers={
                "Host": ORIGIN[8:], "X-Forwarded-Proto": "https", "Content-Type": media, **(headers or {})})
            result = connection.getresponse()
            return result.status, result.headers, result.read()
        finally:
            connection.close()

    def rpc(self, token, method="tools/list", **params):
        return self.post("/mcp", dict(jsonrpc="2.0", id=1, method=method, params=params),
                         headers={"Authorization": "Bearer " + token}, media="application/json")

    def test_remote_listener_separates_owners_and_bearers(self):
        local = self.app.call("access/issue", dict(name="仅本机", scopes=["notes"]))["token"]
        both = self.app.call("access/issue", dict(name="远程", remote=True, scopes=["notes"]))
        with listener(self.app) as server:
            self.assertEqual(server.server_address, ("127.0.0.1", self.port))
            for path in ("/", "/healthz", "/v2/review/list", "/v2/remote/pair", "/v2/access/issue",
                         "/v2/review/approve", "/mcp?access_token=disabled"):
                for method in ("POST", "GET"):
                    self.assertEqual(self.post(path, method=method)[0], 404)
            for header in ({"Host": "other.example"}, {"X-Forwarded-Proto": "http"},
                           {"Origin": "https://different.example"}):
                self.assertEqual(self.post("/mcp", headers=header)[0], 403)
            self.assertEqual(self.post("/mcp", method="GET")[0], 405)
            self.assertEqual(self.post("/mcp")[0], 401)
            self.assertEqual(self.rpc(local)[0], 401)
            status, _, raw = self.rpc(both["token"])
            self.assertEqual(status, 200)
            self.assertEqual(len(json.loads(raw)["result"]["tools"]), 5)
            status, headers, _ = self.rpc(both["token"], "tools/call", name="get_memory")
            self.assertEqual(status, 403)
            self.assertIn('scope="memory"', headers["WWW-Authenticate"])
            self.app.call("access/revoke", dict(id=both["id"]))
            self.assertEqual(self.rpc(both["token"])[0], 401)
            self.assertEqual(self.app.call("access/clients", {})[0]["remote"], False)

    def test_oauth_discovery_http_consent_and_draft(self):
        with listener(self.app):
            code, headers, _ = self.post("/mcp")
            self.assertEqual(code, 401)
            url = "/.well-known/oauth-protected-resource/mcp"
            self.assertIn(ORIGIN + url, headers["WWW-Authenticate"])
            for endpoint in (url, url.removesuffix("/mcp")):
                metadata = json.loads(self.post(endpoint, method="GET")[2])
                self.assertEqual(metadata["resource"], RESOURCE)
                self.assertEqual(metadata["authorization_servers"], [ORIGIN])
            meta = json.loads(self.post("/.well-known/oauth-authorization-server", method="GET")[2])
            self.assertEqual(meta["issuer"], ORIGIN)
            self.assertEqual(meta["code_challenge_methods_supported"], ["S256"])
            self.assertTrue(meta["authorization_response_iss_parameter_supported"])
            status, _, data = self.post("/oauth/register", {
                "redirect_uris": [REDIRECT], "token_endpoint_auth_method": "none", "client_name": "<b>test</b>"
            }, media="application/json")
            self.assertEqual(status, 201)
            self.client = json.loads(data)["client_id"]
            page = "/oauth/authorize?" + urlencode(self.authorize())
            self.assertEqual(self.post(page + "&state=again", method="GET")[0], 400)
            status, headers, body = self.post(page, method="GET")
            self.assertEqual(status, 200)
            self.assertIn(b"&lt;b&gt;", body)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
            nonce = re.search(r'name="request" value="([^"]+)"', body.decode())[1]
            form = dict(request=nonce, code=self.pair(), decision="allow")
            self.assertEqual(self.post("/oauth/authorize", form)[0], 403)
            status, headers, _ = self.post("/oauth/authorize", form, headers={"Origin": ORIGIN})
            self.assertEqual(status, 303)
            callback = parse_qs(urlsplit(headers["Location"]).query)
            self.assertEqual(callback["iss"], [ORIGIN])
            status, _, body = self.post("/oauth/token", self.exchange(callback["code"][0]))
            self.assertEqual(status, 200)
            reply = json.loads(body)
            self.assertEqual(reply["scope"], "notes submit")
            token = reply["access_token"]
            hello = json.loads(self.rpc(token, "initialize")[2])["result"]
            self.assertIn("禁止自动归档", hello["instructions"])
            tools = json.loads(self.rpc(token)[2])["result"]["tools"]
            self.assertEqual(len(tools), 8)
            proposals = {t["name"]: t["description"] for t in tools if t["name"].startswith("propose_")}
            self.assertEqual(set(proposals), {"propose_note", "propose_update", "propose_links"})
            for description in proposals.values():
                self.assertIn("明确确认提交", description)
            with self.assertRaises(Error):
                self.app.gateway.client(token)  # Remote access token cannot be used on the workbench port.
            _, _, data = self.rpc(token, "tools/call", name_of_tool="unknown")
            self.assertTrue(json.loads(data)["result"]["isError"])
            _, _, data = self.rpc(token, "tools/call", **{"name": "propose_note", "arguments": {
                "path": "待审核.md", "content": "实验记录", "reason": "归档"}})
            self.assertEqual(json.loads(data)["result"]["structuredContent"]["state"], "pending")
            self.assertEqual(self.app.reviews.pending, 1)
            self.assertFalse((self.ws.folder / "待审核.md").exists())
            self.assertEqual(self.post("/oauth/revoke", dict(client_id=self.client, token=token))[0], 200)
            self.assertEqual(self.rpc(token)[0], 401)

    def test_callback_pair_scope_and_pkce_binding(self):
        for changes in ({"resource": ORIGIN}, {"code_challenge_method": "plain"}, {"state": ""},
                        {"redirect_uri": OTHER}, {"scope": "root"}, {"scope": "submit"},
                        {"code_challenge": "short"}, {"response_type": "token"}):
            with self.assertRaises(OAuthError):
                self.auth.begin(self.authorize(**changes))
        with self.assertRaises(OAuthError):
            self.auth.register(dict(redirect_uris=[REDIRECT + "?again"]))
        req, _ = self.auth.begin(self.authorize())
        with self.assertRaises(OAuthError):
            self.auth.consent(dict(request=req, code=self.pair(OTHER), decision="allow"))
        req, _ = self.auth.begin(self.authorize())
        denied = self.auth.consent(dict(request=req, decision="deny"))
        self.assertEqual(parse_qs(urlsplit(denied).query)["error"], ["access_denied"])
        self.assertNotIn("code=", denied)
        with self.assertRaises(OAuthError):
            self.auth.consent(dict(request=req, code=self.pair(), decision="allow"))
        pair = self.pair()
        req, _ = self.auth.begin(self.authorize())
        self.auth.consent(dict(request=req, code=pair, decision="allow"))
        req, _ = self.auth.begin(self.authorize())
        with self.assertRaises(OAuthError):
            self.auth.consent(dict(request=req, code=pair, decision="allow"))
        for change in (dict(redirect_uri=OTHER), dict(client_id=self.register()["client_id"]),
                       dict(code_verifier="z"*60), dict(resource=ORIGIN), dict(resource="")):
            with self.assertRaises(OAuthError):
                self.auth.exchange(self.exchange(self.consent(), **change), None)
        params = self.exchange(self.consent(scope="notes"))
        self.assertEqual(self.auth.exchange(params, None)["scope"], "notes")
        with self.assertRaises(OAuthError):
            self.auth.exchange(params, None)

    def test_client_authentication_methods(self):
        for method in ("client_secret_basic", "client_secret_post"):
            info = self.register(method)
            params = self.exchange(self.consent(client_id=info["client_id"]), client_id=info["client_id"])
            with self.assertRaises(OAuthError):
                self.auth.exchange(params, None)
            with self.assertRaises(OAuthError):
                self.auth.exchange(dict(params, client_secret="bad"), None)
            if method == "client_secret_basic":
                key = info["client_id"] + ":" + info["client_secret"]
                basic = "Basic " + base64.b64encode(key.encode()).decode()
                del params["client_id"]
                result = self.auth.exchange(params, basic)
            else:
                result = self.auth.exchange(dict(params, client_secret=info["client_secret"]), None)
            self.assertTrue(result["access_token"])

    def test_refresh_rotation_reuse_and_local_revocation(self):
        first = self.issue()
        refresh = dict(grant_type="refresh_token", resource=RESOURCE, client_id=self.client,
                       refresh_token=first["refresh_token"])
        with self.assertRaises(OAuthError):
            self.auth.exchange(dict(refresh, scope="memory"), None)
        restarted = Authorization(self.ws.store)
        second = restarted.exchange(refresh, None)
        self.assertNotEqual(first["refresh_token"], second["refresh_token"])
        with self.assertRaises(Error):
            self.auth.principal(first["access_token"])
        self.assertEqual(self.auth.principal(second["access_token"])["scopes"], ["notes", "submit"])
        with self.assertRaises(OAuthError):
            self.auth.exchange(refresh, None)
        with self.assertRaises(Error):
            self.auth.principal(second["access_token"])
        current = self.issue()
        grants = self.app.call("remote/status", {})["clients"]
        self.assertEqual(len(grants), 1)
        self.app.call("remote/revoke", dict(id=grants[0]["id"]))
        with self.assertRaises(Error):
            self.auth.principal(current["access_token"])
        with self.assertRaises(OAuthError):
            self.auth.exchange(dict(refresh, refresh_token=current["refresh_token"]), None)
        raw = self.auth.path.read_bytes()
        for secret in (first["refresh_token"], second["access_token"], current["access_token"]):
            self.assertNotIn(secret.encode(), raw)

    def test_remote_expiration(self):
        req, _ = self.auth.begin(self.authorize())
        pair = self.pair()
        with patch("time.monotonic", return_value=10**12), self.assertRaises(OAuthError):
            self.auth.consent(dict(request=req, decision="allow", code=pair))
        code = self.consent()
        with patch("time.monotonic", return_value=10**12), self.assertRaises(OAuthError):
            self.auth.exchange(self.exchange(code), None)
        tokens = self.issue()
        import time
        t = time.time()
        with patch("time.time", return_value=t + ACCESS_SECONDS + 1), self.assertRaises(Error):
            self.auth.principal(tokens["access_token"])
        with patch("time.time", return_value=t + GRANT_SECONDS + 1), self.assertRaises(OAuthError):
            self.auth.exchange(dict(grant_type="refresh_token", client_id=self.client, resource=RESOURCE,
                                    refresh_token=tokens["refresh_token"]), None)

    def test_remote_restore_and_config_binding(self):
        tokens = self.issue()
        both = self.app.call("access/issue", dict(name="外部", scopes=["notes"], remote=True))
        backup = self.root.parent / "backup"
        copy_workspace(self.root, backup)
        restored = WorkspaceApp(Workspace(backup))
        self.assertEqual(restored.call("remote/status", {}), dict(enabled=False))
        with listener(restored) as upstream:
            self.assertIsNone(upstream)
        self.assertFalse((backup / "runtime/remote-oauth.sqlite").exists())
        self.assertFalse((backup / "runtime/mcp-access.json").exists())
        self.assertEqual(self.config, remote_config.configure(self.ws.store, ORIGIN, self.port, [OTHER, REDIRECT]))
        remote_config.configure(self.ws.store, ORIGIN, self.port, [REDIRECT])
        changed = WorkspaceApp(self.ws)
        self.assertEqual(changed.call("remote/status", {})["clients"], [])
        with self.assertRaises(Error):
            changed.authorization.principal(tokens["access_token"])
        with self.assertRaises(Error):
            changed.gateway.client(both["token"], changed.authorization)
        self.assertEqual(changed.gateway.client(both["token"])["id"], both["id"])

    def test_remote_configuration_cli(self):
        for uri in ("http://mcp.example.com", "https://user@mcp.example.com", "https://test:443",
                    "https://test/mcp", "https://example.com?x", "https://*.org", "https://127.0.0.1:0"):
            with self.assertRaises(Error):
                remote_config.validate_url(uri)
        for uri in ("http://bad.example.com/callback", "https://bad.example.com/a#x",
                    "http://localhost/callback", "https://example.com/*", "http://127.0.0.1:1234/../foo"):
            with self.assertRaises(Error):
                remote_config.validate_url(uri, callback=True)
        cli = [sys.executable, "scripts/remote_mcp.py"]

        def run(*args):
            return subprocess.run(cli + list(args) + ["--root", str(self.root)], cwd=Path(__file__).parents[1],
                                  capture_output=True, encoding="utf8")
        with owner(self.ws.store):
            self.assertNotEqual(run("disable").returncode, 0)
        self.assertEqual(run("disable").returncode, 0)
        self.assertIsNone(remote_config.load(self.ws.store))
        cmd = run("configure", "--origin", ORIGIN, "--port", str(self.port), "--redirect-uri", REDIRECT)
        self.assertEqual(cmd.returncode, 0)
        self.assertIn(RESOURCE, run("status").stdout)

    @unittest.skipUnless(os.name == "posix", "POSIX tunnel credentials")
    def test_tunnel_file_is_private(self):
        file = self.root.parent / "token"
        value = self.app.call("access/issue", dict(name="隧道", scopes=["notes"]))["token"]
        file.write_text(value)
        file.chmod(0o644)
        with self.assertRaises(ValueError):
            file_token(str(file))
        file.chmod(0o600)
        self.assertEqual(file_token(str(file)), value)
        other = file.with_name("link")
        other.symlink_to(file)
        with self.assertRaises(OSError):
            file_token(str(other))
