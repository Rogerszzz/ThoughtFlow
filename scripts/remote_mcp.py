"""Offline setup for a single workspace. Never edits a proxy, starts a service or opens public ports."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from thoughtflow.server import owner
from thoughtflow.store import Error
from thoughtflow.workspace.remote_config import CONFIG, DEFAULT_PORT, configure, load
from thoughtflow.workspace.sync import Workspace


def main():
    cli = argparse.ArgumentParser(description="配置本机 HTTPS 代理后的独立 MCP 入口。改变配置会使既有远程授权失效。")
    commands = cli.add_subparsers(dest="action", required=True)
    for action in ("configure", "status", "disable"):
        sub = commands.add_parser(action)
        sub.add_argument("--root", required=True, type=Path)
        if action == "configure":
            sub.add_argument("--origin", required=True, help="公开 HTTPS 源，例如 https://mcp.example.com")
            sub.add_argument("--port", type=int, default=DEFAULT_PORT, help="仅供反向代理访问的本机端口")
            sub.add_argument("--redirect-uri", dest="redirects", action="append", required=True,
                             help="精确的 OAuth 回调地址，每个地址重复一次该参数")
    args = cli.parse_args()
    ws = Workspace(args.root.expanduser().resolve())
    store = ws.store
    if args.action == "status":
        conf = load(store)
    else:
        with owner(store):
            if args.action == "disable":
                (store.runtime / CONFIG).unlink(missing_ok=True)
                conf = None
            else:
                conf = configure(store, args.origin, args.port, args.redirects)
        print("配置随工作台下次启动生效。变更或关闭配置后原有远程授权失效。")
    if conf:
        print(f"公开 MCP 地址  {conf['origin']}/mcp")
        print(f"独立上游  127.0.0.1:{conf['port']}  需配置 HTTPS 代理")
        for uri in conf["redirects"]:
            print("回调  " + uri)
    else:
        print("远程入口已关闭")


if __name__ == "__main__":
    try:
        main()
    except (OSError, Error, ValueError) as exc:
        sys.exit(f"远程接入配置失败 · {exc}")
