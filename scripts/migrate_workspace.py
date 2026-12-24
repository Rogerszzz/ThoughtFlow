"""Offline, one-way switch to file storage. Keep all legacy files and a separate recovery copy."""
import argparse
import json
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.copy_workspace import copy_workspace, ordinary
from thoughtflow.server import owner
from thoughtflow.store import VALID_ID, Error, atomic, check, dumps
from thoughtflow.workspace.sync import validate, MARKER, LEGACY, SCHEMA


def convert(root):
    """Used on an isolated probe copy or while holding the live workspace lock."""
    marker = validate(root, legacy=True)
    check(marker["schema"] == LEGACY, "此库已使用文件存储")
    moved, known = {}, {}
    vault = root / "vault"
    # Preserve old aliases from the last header only. No replay or history index.
    if (vault / "notes").exists():
        for directory in ordinary(vault / "notes").iterdir():
            if not VALID_ID.fullmatch(directory.name):
                continue
            paths = ordinary(directory).glob("[0-9]*-*.md")
            latest = max(paths, key=lambda p: int(p.name.split("-")[0]), default=None)
            if latest:
                with ordinary(latest).open("rb") as stream:
                    check(stream.readline().strip() == b"---", "旧文件头异常，请检查迁移副本")
                    note = json.loads(stream.readline())
                check(note["id"] == directory.name, "旧笔记 ID 不匹配")
                meta = note["workspace"]
                moved[note["id"]] = sorted(set([meta["path"], *meta.get("previous", [])]))
                path = meta["path"]
                known[path] = note["id"] if path not in known else None
    runtime = root / "runtime"
    protected = {p: oid for p, oid in known.items() if oid}
    atomic(runtime / "paths.json", dumps(dict(moved=moved, protected=protected)).encode())
    atomic(runtime / "workspace-id", marker["vault"].encode())
    atomic(root / MARKER, dumps(dict(marker, schema=SCHEMA)).encode())


def migrate(source, destination):
    root = source.expanduser().resolve()
    marker = validate(root, legacy=True)
    check(marker["schema"] == LEGACY, "此库已使用文件存储")
    with owner(SimpleNamespace(runtime=root / "runtime")):
        result = copy_workspace(root, destination, locked=True)
        check(validate(Path(result["target"]), legacy=True) == marker, "备份库号不匹配")
        convert(root)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="旧 0.2 工作区迁移，必须有独立的新备份目录")
    parser.add_argument("source", type=Path)
    parser.add_argument("backup", type=Path)
    args = parser.parse_args()
    try:
        print(dumps(migrate(args.source, args.backup)))
    except (OSError, Error, TypeError, ValueError, KeyError) as exc:
        sys.exit(f"迁移失败 · {exc}")
