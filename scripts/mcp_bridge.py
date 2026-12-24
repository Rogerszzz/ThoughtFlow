"""Local MCP stdio adapter and connectivity check. No workspace or credentials on disk."""
import argparse
from getpass import getpass
from http.client import HTTPConnection, HTTPException
import json
import os
import sys

VERSION = "2025-11-25"


class Client:
    def __init__(self, port, token):
        self.port = port
        self.token = token
        self.version = VERSION
        self.number = 0

    def exchange(self, message):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            raw = json.dumps(message, ensure_ascii=False, allow_nan=False).encode()
            conn.request("POST", "/mcp", raw, {"Content-Type": "application/json",
                         "Accept": "application/json, text/event-stream",
                         "MCP-Protocol-Version": self.version, "Authorization": "Bearer " + self.token})
            response = conn.getresponse()
            if response.status == 202:
                return None
            if response.status != 200:
                raise RuntimeError(f"MCP HTTP {response.status}，请检查端口及客户端授权")
            result = json.load(response)
            if message.get("method") == "initialize" and "result" in result:
                self.version = result["result"]["protocolVersion"]
            return result
        finally:
            conn.close()

    def request(self, method, params=None):
        self.number += 1
        result = self.exchange(dict(jsonrpc="2.0", id=self.number, method=method, params=params or {}))
        if "error" in result:
            raise RuntimeError(result["error"]["message"])
        return result["result"]

    def initialize(self):
        info = self.request("initialize", dict(protocolVersion=VERSION, capabilities={},
                                              clientInfo=dict(name="thoughtflow-check", version="1")))
        self.exchange(dict(jsonrpc="2.0", method="notifications/initialized"))
        return info

    def call(self, name, **arguments):
        result = self.request("tools/call", dict(name=name, arguments=arguments))
        if result.get("isError"):
            raise RuntimeError(result["content"][0]["text"])
        return result["structuredContent"]

    def serve(self):
        # Keep stdout strictly JSON-RPC. Route everything to a fixed path on loopback.
        for line in sys.stdin.buffer:
            msg = None
            try:
                msg = json.loads(line)
                if not isinstance(msg, dict):
                    raise ValueError()
                result = self.exchange(msg)
            except (ValueError, RecursionError):
                result = dict(jsonrpc="2.0", id=None, error=dict(code=-32700, message="JSON 编码无效"))
            except (OSError, HTTPException, RuntimeError):
                if "id" not in msg:
                    continue
                result = dict(jsonrpc="2.0", id=msg["id"],
                              error=dict(code=-32000, message="请检查 ThoughtFlow 本机服务与授权"))
            if result is not None:
                sys.stdout.buffer.write(json.dumps(result, ensure_ascii=True).encode() + b"\n")
                sys.stdout.buffer.flush()


def main():
    p = argparse.ArgumentParser(description="连接已启动的本机 ThoughtFlow 服务")
    p.add_argument("--port", type=int, default=17839)
    p.add_argument("--check", action="store_true", help="查看已授权工具，不访问笔记或提交草稿")
    args = p.parse_args()
    token = os.environ.get("THOUGHTFLOW_MCP_TOKEN")
    if not token and args.check and sys.stdin.isatty():
        token = getpass("MCP 令牌（输入时不显示） ")
    if not token:
        sys.exit("请在客户端环境提供 THOUGHTFLOW_MCP_TOKEN")
    client = Client(args.port, token)
    if args.check:
        info = client.initialize()
        print("ThoughtFlow", info["serverInfo"]["version"], "· MCP", client.version)
        print("\n".join(t["name"] for t in client.request("tools/list")["tools"]))
    else:
        client.serve()


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, HTTPException, ValueError) as exc:
        sys.exit(f"连接失败 · {exc}")
