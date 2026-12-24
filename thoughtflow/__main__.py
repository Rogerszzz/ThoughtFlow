"""ThoughtFlow 0.2 CLI. Always require an explicit local data directory."""
import argparse
import sys
from . import VERSION, workspace
from .store import Error


def main():
    parser = argparse.ArgumentParser(prog="python -m thoughtflow")
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--root", help="独立的 0.2 工作区路径")
    workspace.add_commands(parser.add_subparsers(dest="cmd", required=True))
    opts = parser.parse_args()
    if not opts.root:
        parser.error("请在 workspace 之前用 --root 指定 0.2 工作区")
    workspace.run(opts)


if __name__ == "__main__":
    try:
        main()
    except (OSError, Error, ImportError) as exc:
        print("ThoughtFlow ·", str(exc), file=sys.stderr)
        sys.exit(1)
