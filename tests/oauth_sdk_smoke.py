"""Optional MCP SDK OAuth test. All listeners, TLS material and credentials are temporary and local."""
import asyncio
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
from urllib.parse import parse_qs, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
import httpx
from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientMetadata

ROOT = Path(__file__).resolve().parents[1]
PYTHON = os.getenv("THOUGHTFLOW_PYTHON", sys.executable)
LOCAL = "127.0.0.1"
CALLBACK = "http://127.0.0.1:35432/callback"


def tls(tmp):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, LOCAL)])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(minutes=30))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address(LOCAL))]), critical=False)
            .sign(key, hashes.SHA256()))
    pem = tmp / "test.pem"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    client = ssl.create_default_context(cafile=str(pem))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    private = tmp / "test.key"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    server.load_cert_chain(pem, private)
    private.unlink()
    return server, client, pem


class Proxy(BaseHTTPRequestHandler):
    """Exercise the actual loopback listener through TLS without requiring system Nginx."""
    def log_message(self, *args):
        pass  # Never log OAuth query strings.

    def forward(self):
        size = int(self.headers.get("Content-Length", 0))
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() in {"accept", "authorization", "content-type", "origin", "mcp-protocol-version"}}
        headers.update({"Host": f"{LOCAL}:{self.server.server_port}", "X-Forwarded-Proto": "https"})
        conn = HTTPConnection(LOCAL, self.server.backend, timeout=5)
        try:
            conn.request(self.command, self.path, self.rfile.read(size), headers)
            res = conn.getresponse()
            data = res.read()
            self.send_response(res.status)
            for k, v in res.getheaders():
                if k.lower() not in {"date", "server", "connection", "transfer-encoding", "content-length"}:
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        finally:
            conn.close()

    do_GET = do_POST = forward


@contextmanager
def services(tmp):
    server_tls, trust, pem = tls(tmp)
    with ThreadingHTTPServer((LOCAL, 0), Proxy) as proxy:
        proxy.socket = server_tls.wrap_socket(proxy.socket, server_side=True)
        origin = f"https://{LOCAL}:{proxy.server_port}"
        with socket.socket() as sock:
            sock.bind((LOCAL, 0))
            proxy.backend = sock.getsockname()[1]
            env = {**os.environ, "PYTHONUTF8": "1"}
            root = str(tmp / "book")
            base = [PYTHON, "-m", "thoughtflow", "--root", root, "workspace"]
            subprocess.run(base + ["init"], cwd=ROOT, env=env, check=True)
            subprocess.run([PYTHON, "scripts/remote_mcp.py", "configure", "--root", root, "--origin", origin,
                            "--port", str(proxy.backend), "--redirect-uri", CALLBACK], cwd=ROOT, env=env, check=True)
        listener = threading.Thread(target=proxy.serve_forever, args=(0.05,))
        with subprocess.Popen(base + ["serve", "--no-browser", "--port", "0"], cwd=ROOT, env=env,
                              stdout=subprocess.PIPE, text=True, encoding="utf8") as proc:
            listener.start()
            try:
                local = next(line.strip() for line in proc.stdout if line.startswith(f"http://{LOCAL}:"))
                yield local, origin, trust, pem
            finally:
                proxy.shutdown()
                listener.join()
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()


class MemoryStore:
    tokens = info = None

    async def get_tokens(self):
        return self.tokens

    async def set_tokens(self, tokens):
        self.tokens = tokens

    async def get_client_info(self):
        return self.info

    async def set_client_info(self, info):
        self.info = info


class Consent(HTMLParser):
    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "input" and fields.get("name") == "request":
            self.request = fields["value"]


async def exercise(local, origin, trust, pem):
    resource = origin + "/mcp"
    callback = None
    store = MemoryStore()
    headers = {"Origin": local.rstrip("/"), "X-ThoughtFlow": "local"}

    async def local_only(request):
        if (request.url.scheme, request.url.host, request.url.port) != ("https", LOCAL, httpx.URL(origin).port):
            raise RuntimeError("Unexpected SDK destination")

    options = dict(verify=trust, trust_env=False, event_hooks={"request": [local_only]})
    async with httpx.AsyncClient(**options) as browser, httpx.AsyncClient(
        base_url=local, trust_env=False, headers=headers
    ) as desk:
        async def authorize(url):
            nonlocal callback
            assert callback is None, "unexpected second authorization prompt"
            args = parse_qs(urlsplit(url).query)
            assert args["code_challenge_method"] == ["S256"] and args["resource"] == [resource]
            page = await browser.get(url)
            page.raise_for_status()
            form = Consent()
            form.feed(page.text)
            pair = await desk.post("v2/remote/pair", json=dict(
                redirect_uri=CALLBACK, scopes=["notes", "submit", "memory"]))
            pair.raise_for_status()
            response = await browser.post(origin + "/oauth/authorize", headers={"Origin": origin}, data={
                "request": form.request, "code": pair.json()["code"], "decision": "allow"})
            assert response.status_code in (302, 303)
            location = response.headers["location"]
            assert location.split("?", 1)[0] == CALLBACK
            result = parse_qs(urlsplit(location).query)
            callback = result["code"][0], result["state"][0]  # SDK verifies state, no outside callback.

        async def receive():
            return callback

        metadata = OAuthClientMetadata(redirect_uris=[CALLBACK], client_name="ThoughtFlow SDK test",
                                       token_endpoint_auth_method="none", scope="notes submit memory")
        auth = OAuthClientProvider(resource, metadata, store, authorize, receive)
        async with httpx.AsyncClient(**options, auth=auth) as http:
            async with streamable_http_client(resource, http_client=http) as (reader, writer, _):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    assert auth.context.protected_resource_metadata and auth.context.oauth_metadata
                    assert store.info.client_id and store.tokens.refresh_token
                    names = {t.name for t in (await session.list_tools()).tools}
                    assert "search_notes" in names and "propose_note" in names
                    first = store.tokens
                    auth.context.token_expiry_time = 1  # Exercise SDK refresh with no clock change.
                    result = await session.call_tool("search_notes", {"query": "输入整形"})
                    assert not result.isError and result.structuredContent["items"] == []
                    assert store.tokens.access_token != first.access_token
                    assert store.tokens.refresh_token != first.refresh_token
                    draft = await session.call_tool("propose_note", {
                        "path": "输入整形.md", "reason": "OAuth 演练", "content": "仅提交审核"})
                    assert not draft.isError and draft.structuredContent["state"] == "pending"
        assert (await desk.post("v2/review/list", json={})).json()["counts"]["pending"] == 1
        token = store.tokens
        subprocess.run([PYTHON, "scripts/check_remote.py", "--origin", origin, "--ca-file", str(pem),
                        "--check-token"], cwd=ROOT, check=True, timeout=20,
                       env={**os.environ, "THOUGHTFLOW_MCP_TOKEN": token.access_token, "PYTHONUTF8": "1"})
        revoke = await browser.post(origin + "/oauth/revoke", data={
            "client_id": store.info.client_id, "token": token.refresh_token, "token_type_hint": "refresh_token"})
        assert revoke.status_code == 200
        denied = await browser.post(resource, headers={"Authorization": "Bearer " + token.access_token},
                                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert denied.status_code == 401
        print("OAuth SDK · verified local TLS · discovery · registration · PKCE · refresh · draft · revocation")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work, services(Path(work)) as endpoints:
        asyncio.run(exercise(*endpoints))
