"""Check a disposable workspace with this release. Never start polling or AI."""
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.copy_workspace import copy_workspace
from scripts.releases import validate_data, LEGACY, MARKER, read
from scripts.migrate_workspace import convert
from thoughtflow.server import owner
from thoughtflow.store import Error, check
from thoughtflow.workspace.sync import Workspace
from thoughtflow.workspace.web import make_server


def check_copy(root):
    ws = Workspace(root)
    with owner(ws.store), make_server(ws, 0) as server:
        app = server.app
        check(app.synced is not None and not app.last_error, app.last_error or "扫描失败")
        check(not app.gateway.clients and not app.authorization.site and
              not (ws.store.runtime / "remote-oauth.sqlite").exists(), "副本不应包含远程入口或 MCP 授权")
        app.call("review/list", {})
        check(not app.mentor.state.get("fault"), "导师配置校验失败")
        check(app.mentor.state["schedule"].get("due") is None, "校验副本的定时分析未暂停")
        print(f"版本预检通过 · {len(app.data['nodes'])} 篇笔记", flush=True)


def probe(backup, vault):
    with tempfile.TemporaryDirectory(dir=backup.parent, prefix=".probe-") as tmp:
        replica = Path(tmp) / "probe"
        copy_workspace(backup, replica)
        validate_data(replica, vault)
        if read(replica / MARKER)["schema"] == LEGACY:
            convert(replica)
        check_copy(replica)


if __name__ == "__main__":
    try:
        if len(sys.argv) != 3:
            sys.exit("此脚本由服务管理器调用，需要备份路径及库号")
        probe(Path(sys.argv[1]), sys.argv[2])
    except (Error, OSError, ValueError, RuntimeError, KeyError) as exc:
        sys.exit(f"版本预检失败 · {exc}")
