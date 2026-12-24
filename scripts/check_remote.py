"""Check one ThoughtFlow HTTPS origin. No redirects, registration, consent or tools/call."""
import argparse
from getpass import getpass
from http.client import HTTPSConnection, HTTPException
import json
import os
import re
import ssl
import sys
from urllib.parse import urlsplit

PROTOCOL = "2025-11-25"
RESOURCE = "/.well-known/oauth-protected-resource"
AUTHORITY = "/.well-known/oauth-authorization-server"
MAX_RESPONSE = 1024 * 1024


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def check_remote(origin, ca_file=None, token=None):
    address = urlsplit(origin)
    require(address.scheme == "https" and address.hostname and address.username is None
            and origin in ("https://" + address.netloc, "https://" + address.netloc + "/")
            and not re.search(r"[\s\\%]", origin) and address.port != 0 and not address.netloc.endswith(":"),
            "请填写 HTTPS 站点根地址，可带端口，不含凭据、路径或参数")
    origin = "https://" + address.netloc
    tls = ssl.create_default_context(cafile=ca_file)

    def request(path, status=200, payload=None, authenticated=False):
        # Every request uses the operator-selected origin, never a URL supplied by a response.
        headers = {"Accept": "application/json"}
        body = None
        if payload is not None:
            headers.update({"Content-Type": "application/json", "MCP-Protocol-Version": PROTOCOL,
                            "Accept": "application/json, text/event-stream"})
            body = json.dumps(payload).encode()
        if authenticated:
            headers["Authorization"] = "Bearer " + token
        conn = HTTPSConnection(address.hostname, address.port, context=tls, timeout=10)
        try:
            conn.request("POST" if body else "GET", path, body, headers)
            response = conn.getresponse()
            require(response.status == status, f"{path} 返回 HTTP {response.status}，预期 {status}")
            if status == 401:
                return response.getheader("WWW-Authenticate", "")
            if status == 202:
                return
            require(response.headers.get_content_type() == "application/json", f"{path} 未返回 JSON")
            raw = response.read(MAX_RESPONSE + 1)
            require(len(raw) <= MAX_RESPONSE, f"{path} 响应过大")
            value = json.loads(raw)
            require(isinstance(value, dict), f"{path} JSON 结构不正确")
            return value
        finally:
            conn.close()

    init = dict(jsonrpc="2.0", id=1, method="initialize", params=dict(
        protocolVersion=PROTOCOL, capabilities={}, clientInfo=dict(name="thoughtflow-remote-check", version="1")))
    challenge = request("/mcp", 401, init)
    target = re.search(r'(?:^|,\s*)resource_metadata\s*=\s*"([^"]+)"', challenge[7:], re.I)
    require(challenge[:7].lower() == "bearer " and target and
            target[1] in (origin + RESOURCE + "/mcp", origin + RESOURCE), "401 缺少本站的资源发现地址")
    resource = request(target[1][len(origin):])
    require(resource.get("resource") == origin + "/mcp" and resource.get("authorization_servers") == [origin],
            "资源标识或授权服务器地址不匹配")
    issuer = request(AUTHORITY)
    require(issuer.get("issuer") == origin, "OAuth issuer 与公开地址不一致")
    for field, path in (("authorization", "authorize"), ("token", "token"), ("registration", "register"),
                        ("revocation", "revoke")):
        require(issuer.get(field + "_endpoint") == origin + "/oauth/" + path, f"{field}_endpoint 地址不匹配")
    methods = issuer.get("code_challenge_methods_supported")
    require(isinstance(methods, list) and "S256" in methods, "未声明 PKCE S256")
    if token is None:
        return []
    require(isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token), "访问令牌格式无效")

    def rpc(payload):
        result = request("/mcp", payload=payload, authenticated=True)
        require(result.get("jsonrpc") == "2.0" and result.get("id") == payload["id"]
                and isinstance(result.get("result"), dict), "MCP 响应错误，请核对版本与权限")
        return result["result"]

    require(rpc(init).get("protocolVersion") == PROTOCOL, "MCP 协议版本不匹配")
    request("/mcp", 202, dict(jsonrpc="2.0", method="notifications/initialized"), authenticated=True)
    tools = rpc(dict(jsonrpc="2.0", method="tools/list", params={}, id=2)).get("tools")
    require(isinstance(tools, list) and tools and all(isinstance(t, dict) and isinstance(t.get("name"), str)
                                                      for t in tools), "没有可用的 MCP 工具")
    return [t["name"] for t in tools]


def main():
    parser = argparse.ArgumentParser(description="检查 ThoughtFlow 远程 MCP 与 OAuth 发现配置")
    parser.add_argument("--origin", required=True, help="公开 HTTPS 根地址，例如 https://mcp.example.com")
    parser.add_argument("--ca-file", help="本地测试用 CA 证书文件，保留主机名和证书校验")
    parser.add_argument("--check-token", action="store_true", help="额外检查已有访问令牌并统计可用工具")
    args = parser.parse_args()
    token = None
    if args.check_token:
        token = os.environ.get("THOUGHTFLOW_MCP_TOKEN")
        if not token and sys.stdin.isatty():
            token = getpass("MCP 访问令牌（输入时不显示） ")
        if not token:
            sys.exit("请通过终端或环境变量 THOUGHTFLOW_MCP_TOKEN 提供访问令牌")
    try:
        names = check_remote(args.origin, args.ca_file, token)
    except RuntimeError as error:
        sys.exit(f"检查未通过 · {error}")
    except ssl.SSLCertVerificationError:
        sys.exit("HTTPS 证书校验失败，请核对站点域名和证书链")
    except (OSError, HTTPException, ValueError, RecursionError):
        sys.exit("检查未通过，请核对地址、证书、连通性和服务器响应")
    print("HTTPS、401 质询、资源和 OAuth 授权服务器发现检查通过")
    if token:
        print(f"令牌可用 · MCP 初始化成功 · 可用工具 {len(names)} 个")


if __name__ == "__main__":
    main()
