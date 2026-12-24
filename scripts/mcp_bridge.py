"""Local MCP stdio adapter and connectivity check. No workspace or credentials on disk."""
import argparse
from getpass import getpass
from http.client import HTTPConnection, HTTPException
from pathlib import Path
import json
import os
import re
import stat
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


def file_token(path):
    """For a POSIX tunnel service with a dedicated, owner-only credential file."""
    if os.name != "posix" or not os.path.isabs(path):
        raise ValueError("令牌文件只接受 POSIX 绝对路径，其他平台请使用环境变量")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                info.st_nlink != 1 or info.st_mode & 0o077 or info.st_size > 128):
            raise ValueError("令牌文件须归运行用户所有，只允许本人读取")
        value = stream.read(129).strip()
        if not re.fullmatch(rb"tf2_[a-zA-Z0-9_-]{43}", value):
            raise ValueError("请使用工作台生成的独立令牌")
        return value.decode("ascii")


def main():
    p = argparse.ArgumentParser(description="连接已启动的本机 ThoughtFlow 服务")
    p.add_argument("--port", type=int, help="本机工作台端口，默认 17839")
    p.add_argument("--installed", action="store_true", help="自动查找托管实例的端口和隧道令牌")
    p.add_argument("--config-dir", type=Path, help="隧道配置目录，默认自动发现")
    p.add_argument("--check", action="store_true", help="查看已授权工具，不访问笔记或提交草稿")
    p.add_argument("--token-file", help="隧道使用的独立令牌文件，仅 POSIX，建议权限 600")
    args = p.parse_args()
    if args.installed or args.config_dir:
        # The tunnel uses Python -I and runs outside the checkout.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from scripts.manage import config_home, INSTANCE
        config = config_home(args.config_dir)
        args.token_file = args.token_file or str(config / "tunnel.token")
        if args.port is None and (config / INSTANCE).is_file():
            args.port = json.loads((config / INSTANCE).read_bytes()).get("port")
    if args.port is None:
        args.port = 17839
    if type(args.port) is not int or not 1 <= args.port <= 65535:
        p.error("端口应为 1 至 65535")
    token = file_token(args.token_file) if args.token_file else os.environ.get("THOUGHTFLOW_MCP_TOKEN")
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
