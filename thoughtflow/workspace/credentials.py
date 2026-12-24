"""Model keys live outside the workspace and its backups, in the owner's configuration."""
from contextlib import contextmanager
import json
import os
import re
import stat

from scripts import manage, service
from ..server import file_lock
from ..store import Error, check, digest, dumps

PROBLEM = "无法使用模型密钥文件，请检查配置目录、secrets.json 的权限和内容后重启服务"
INVALID = (OSError, RuntimeError, ValueError, RecursionError, KeyError, TypeError, Error)


def _path(root):
    # The Linux installer also discovers custom and legacy unit locations.
    folder = service.config_root() / "thoughtflow" if os.name == "nt" else manage.config_home()
    check(not folder.is_symlink() and not folder.is_junction(), PROBLEM)
    folder = folder.resolve()
    check(not folder.is_relative_to(manage.PROJECT) and not folder.is_relative_to(root)
          and not any((p / "vault/vault.json").exists() for p in (folder, *folder.parents)), PROBLEM)
    if folder.exists() and os.name == "posix":
        info = folder.stat()
        check(info.st_uid == os.getuid() and not info.st_mode & 0o022, PROBLEM)
    return folder / "secrets.json"


def _read(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}
    check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not path.is_junction()
          and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT, PROBLEM)
    if os.name == "posix":
        check(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600, PROBLEM)
    with path.open("rb") as stream:
        check(os.path.samestat(info, os.fstat(stream.fileno())), PROBLEM)
        data = json.load(stream)
    check(isinstance(data, dict) and data.get("version") == 1 and isinstance(data.get("keys"), dict), PROBLEM)
    for slot, row in data["keys"].items():
        check(re.fullmatch("[0-9a-f]{64}", slot) and isinstance(row, dict)
              and isinstance(row.get("base"), str) and isinstance(row.get("key"), str)
              and re.fullmatch("[!-~]{1,4096}", row["key"]), PROBLEM)
    return data["keys"]


def _write(path, records):
    # NamedTemporaryFile creates a private file before writing any plaintext.
    service.atomic(path, dumps(dict(version=1, keys=records)) + "\n")


class Credentials:
    def __init__(self, store):
        self.root = store.root
        self.scope = [os.path.normcase(str(store.root)), store.id]
        marker = store.runtime / "demo-vault"
        self.demo = marker.is_file() and marker.read_bytes() == store.id.encode()
        self.error = ""

    def slot(self, pid):
        # A restored copy can have the original vault and model IDs.
        return digest(dumps([*self.scope, pid]).encode())

    def load(self, profiles):
        if self.demo or not profiles:
            return {}
        try:
            records = _read(_path(self.root))
            return {p["id"]: row for p in profiles
                    if p["requiresKey"] and (row := records.get(self.slot(p["id"])))
                    and row["base"] == p["base"]}
        except INVALID:
            self.error = PROBLEM
            return {}

    @contextmanager
    def change(self, pid, base, key):
        """Serialize edits across vaults and compensate if the profile write fails."""
        if self.demo:
            yield
            return
        check(not self.error, PROBLEM, 409)
        try:
            path = _path(self.root)
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            lock = path.with_suffix(".lock")
            check(not lock.is_symlink() and not lock.is_junction()
                  and (not lock.exists() or (lock.is_file() and lock.stat().st_nlink == 1)), PROBLEM)
            with file_lock(lock, "正在保存模型密钥，请重试"):
                previous = _read(path)
                updated = previous.copy()
                slot = self.slot(pid)
                if key:
                    updated[slot] = dict(base=base, key=key)
                else:
                    updated.pop(slot, None)
                if updated != previous:
                    _write(path, updated)
                try:
                    yield
                except BaseException:
                    if updated != previous:
                        _write(path, previous)
                    raise
        except INVALID:
            raise Error("模型配置未保存，请检查配置目录及密钥文件权限后重试", 409) from None
