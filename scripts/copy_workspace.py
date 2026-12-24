"""Copy or restore a stopped file workspace to a new path. Never merge or overwrite."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from thoughtflow.server import owner
from thoughtflow.store import Error, atomic, check, dumps
from thoughtflow.workspace.files import inventory
from thoughtflow.workspace.sync import MARKER, Workspace
from thoughtflow.workspace.review import backup_reviews


def ordinary(path):
    check(not path.is_symlink() and not path.is_junction() and
          (path.is_dir() or (path.is_file() and path.stat().st_nlink == 1)),
          f"不复制链接或特殊文件 · {path.name}")
    return path


def filter_tree(folder, names):
    for name in names:
        ordinary(Path(folder) / name)
    return []


def copy_workspace(source, destination):
    src = source.expanduser().resolve()
    dest = destination.expanduser().absolute()
    check(not dest.is_symlink() and not dest.exists(), "目标必须是不存在的新路径")
    dest = dest.resolve()
    check(not dest.is_relative_to(src) and not dest.is_relative_to(PROJECT)
          and not any((p / MARKER).exists() or (p / "vault/vault.json").exists()
                      for p in dest.parents), "请使用独立目标目录")
    ws = Workspace(src)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with owner(ws.store), tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        staged = Path(tmp) / "workspace"
        staged.mkdir()
        before = inventory(ws.folder)
        shutil.copyfile(ordinary(src / MARKER), staged / MARKER)
        for name in ("knowledge", "vault"):
            shutil.copytree(ordinary(src / name), staged / name, ignore=filter_tree, symlinks=True)
        (staged / "runtime").mkdir()
        # Carry decisions and memory, never an external client's access grant.
        backup_reviews(src / "runtime", staged / "runtime", ws.store.id)
        for name in ("workspace-recent.json", "demo-vault"):
            file = src / "runtime" / name
            if file.exists():
                shutil.copyfile(ordinary(file), staged / "runtime" / name)
        config = src / "runtime/mentor.json"
        if config.exists():
            data = json.loads(ordinary(config).read_bytes())
            data["schedule"]["due"] = None
            atomic(staged / "runtime/mentor.json", dumps(data).encode())
        check(before == inventory(ws.folder), "复制期间笔记发生变化，请重试")
        replica = Workspace(staged)
        # Validate the archive without scanning or editing any copied Markdown.
        # A subsequent first scan includes offline changes since the last index.
        report = replica.store.verify()
        check(not dest.exists() and not dest.is_symlink(), "目标已存在")
        staged.rename(dest)
        return dict(report, target=str(dest), notes=len(before))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="离线备份或恢复到新目录，自动暂停副本的定时分析")
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    opts = parser.parse_args()
    try:
        print(dumps(copy_workspace(opts.source, opts.destination)))
    except (OSError, Error, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"复制失败 · {exc}")
