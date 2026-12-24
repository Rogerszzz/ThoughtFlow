"""Read-only source templates, editable copies with fresh note IDs."""
from pathlib import Path

from ..store import check, atomic
from .sync import Workspace, initialize
from . import files

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "knowledge"


def create_demo(root):
    paths = files.inventory(EXAMPLES)
    check(paths, "示例笔记目录为空")
    data = {}
    for name, stamp in paths.items():
        template = files.parse(files.read(EXAMPLES, name, stamp))
        check(template.needs_id, f"示例不应携带使用者 ID · {name}")
        data[name] = template.bytes()
    initialize(root)
    ws = Workspace(root)
    for name, raw in data.items():
        files.create(ws.folder, name, raw)
    result = ws.scan()
    atomic(ws.store.runtime / "demo-vault", ws.store.id.encode())
    return dict(result, knowledge=str(ws.folder))
