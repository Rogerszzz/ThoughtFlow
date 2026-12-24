"""No sockets or credentials are needed to exercise the HTTPS diagnostic."""
from email.message import Message
from io import StringIO
import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import Mock, patch

from scripts import check_remote as probe


ORIGIN = "https://mcp.example.com:9443"
TOKEN = "synthetic-token-for-checks"


def response(status, data=None, challenge=""):
    msg = Message()
    msg["Content-Type"] = "application/json; charset=utf-8"
    result = Mock(status=status, headers=msg)
    result.getheader.return_value = challenge
    result.read.return_value = json.dumps(data).encode()
    return result


class RemoteCheckTests(unittest.TestCase):
    def setUp(self):
        self.issuer = dict(issuer=ORIGIN, code_challenge_methods_supported=["S256"],
                           authorization_endpoint=ORIGIN + "/oauth/authorize",
                           registration_endpoint=ORIGIN + "/oauth/register",
                           token_endpoint=ORIGIN + "/oauth/token", revocation_endpoint=ORIGIN + "/oauth/revoke")
        self.resource = dict(resource=ORIGIN + "/mcp", authorization_servers=[ORIGIN])
        self.tls = self.enterContext(patch.object(probe.ssl, "create_default_context"))
        self.https = self.enterContext(patch.object(probe, "HTTPSConnection"))
        self.challenge = f'Bearer realm="ThoughtFlow", resource_metadata="{ORIGIN}{probe.RESOURCE}/mcp"'

    def requests(self, authenticated=False):
        self.responses = [response(401, challenge=self.challenge), response(200, self.resource),
                          response(200, self.issuer)]
        if authenticated:
            self.responses += [
                response(200, dict(jsonrpc="2.0", id=1, result=dict(protocolVersion=probe.PROTOCOL))),
                response(202),
                response(200, dict(jsonrpc="2.0", id=2, result=dict(tools=[dict(name="read_note")])))]
        self.https.return_value.getresponse.side_effect = self.responses

    def test_remote_discovery_requires_https_and_keeps_credentials_local(self):
        for bad in ("http://mcp.example.com", "https://user@host", ORIGIN + "/mcp", ORIGIN + "?a",
                    ORIGIN + "#frag", ORIGIN + "\n", "https://bad:0", "https://bad:99999"):
            with self.subTest(origin=bad), self.assertRaises((RuntimeError, ValueError)):
                probe.check_remote(bad)
        self.https.assert_not_called()
        self.challenge = f'Bearer resource_metadata="{ORIGIN}{probe.RESOURCE}"'
        self.requests()
        with patch.dict(os.environ, THOUGHTFLOW_MCP_TOKEN=TOKEN):
            self.assertEqual(probe.check_remote(ORIGIN + "/", "ca.pem"), [])
        self.tls.assert_called_once_with(cafile="ca.pem")
        calls = self.https.return_value.request.call_args_list
        self.assertEqual([c.args[:2] for c in calls], [
            ("POST", "/mcp"), ("GET", probe.RESOURCE), ("GET", probe.AUTHORITY)])
        self.assertTrue(all("Authorization" not in c.args[3] for c in calls))

    def test_remote_check_token_initializes_but_never_calls_tools(self):
        self.requests(authenticated=True)
        self.assertEqual(probe.check_remote(ORIGIN, token=TOKEN), ["read_note"])
        self.https.assert_called_with("mcp.example.com", 9443, context=self.tls.return_value, timeout=10)
        calls = self.https.return_value.request.call_args_list
        self.assertEqual(len(calls), 6)
        self.assertEqual(calls[1].args[1], probe.RESOURCE + "/mcp")
        self.assertEqual([json.loads(c.args[2])["method"] for c in calls[3:]],
                         ["initialize", "notifications/initialized", "tools/list"])
        for i, call in enumerate(calls):
            self.assertEqual(call.args[3].get("Authorization"), "Bearer " + TOKEN if i >= 3 else None)
        self.assertEqual(self.https.return_value.close.call_count, 6)

    def test_remote_check_refuses_redirects_mismatches_and_open_access(self):
        for first in [response(301), response(200), response(401), response(401, challenge=(
                'Bearer resource_metadata="https://other.invalid/.well-known/oauth-protected-resource"'))]:
            self.https.reset_mock()
            self.https.return_value.getresponse.side_effect = [first]
            with self.assertRaises(RuntimeError):
                probe.check_remote(ORIGIN, token=TOKEN)
            self.assertEqual(self.https.call_count, 1)
        for field in ("issuer", "token_endpoint", "code_challenge_methods_supported"):
            with patch.dict(self.issuer, {field: "unexpected"}), self.assertRaises(RuntimeError):
                self.requests()
                probe.check_remote(ORIGIN, token=TOKEN)
        self.resource["resource"] = ORIGIN + "/"
        self.requests()
        with self.assertRaises(RuntimeError):
            probe.check_remote(ORIGIN, token=TOKEN)

    def test_remote_cli_never_echoes_token_or_response_body(self):
        self.requests(authenticated=True)
        self.responses[3] = response(401, {"error": TOKEN})
        with patch.dict(os.environ, THOUGHTFLOW_MCP_TOKEN=TOKEN), \
                patch.object(probe.sys, "argv", ["check_remote", "--origin", ORIGIN, "--check-token"]), \
                patch.object(probe.sys, "stdout", new_callable=StringIO) as output, \
                self.assertRaises(SystemExit) as caught:
            probe.main()
        self.assertNotIn(TOKEN, output.getvalue() + str(caught.exception))
        self.assertIn("401", str(caught.exception))

    def test_nginx_template_routes_only_the_remote_protocol(self):
        text = (Path(__file__).resolve().parents[1] / "examples/nginx/thoughtflow-mcp.conf").read_text()
        rules = [re.compile(pattern) for pattern in re.findall(r'"~([^"]+)"', text)]
        allowed = ["GET:" + probe.AUTHORITY, "GET:" + probe.RESOURCE, "GET:" + probe.RESOURCE + "/mcp",
                   "POST:/mcp", "GET:/oauth/authorize?client_id=demo&redirect_uri=https%3A%2F%2Fx.example",
                   "POST:/oauth/token", "POST:/oauth/register", "POST:/oauth/revoke", "POST:/oauth/authorize"]
        for item in allowed:
            self.assertTrue(any(p.fullmatch(item) for p in rules), item)
        for item in ("GET:/", "POST:/v2/access/issue", "GET:/oauth/token", "POST:/mcp?token=value",
                     "GET:/healthz", "POST:/mcp/", "GET:/oauth/authorize/extra", "POST:/oauth/Register"):
            self.assertFalse(any(p.fullmatch(item) for p in rules), item)
        self.assertRegex(text, r"default\s+denied;")
        self.assertIn("proxy_pass_request_headers off;", text)
        self.assertIn("proxy_set_header X-Forwarded-Proto https;", text)
        self.assertEqual(re.findall(r"proxy_pass (.*?);", text), ["http://127.0.0.1:17842"])


if __name__ == "__main__":
    unittest.main()
