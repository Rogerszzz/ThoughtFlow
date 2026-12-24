"""Browser-only trash. Moving and permanently deleting require separate confirmations."""
import json
import logging
import os
import re
import stat
import time
from pathlib import Path

from ..store import Error, atomic, check, digest, dumps, now, uid
from . import files, links
from .sync import validate

BIN = ".thoughtflow-trash"
IDENT = re.compile(r"tr_[0-9a-f]{32}")
CHANGED = "删除范围或文件已变化，请先同步目录，重新确认"
BIN_CHANGED = "回收站内容已变化，请重新打开回收站并确认范围"


def _ordinary(path, directory):
    info = path.lstat()
    check(not files._redirected(info) and path.resolve(strict=True) == path and
          (stat.S_ISDIR(info.st_mode) and not path.is_mount() if directory else
           stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
          "无法操作链接、特殊文件、挂载点或重定向目录", 409)
    return info


def _target(folder, kind, path, *, restore=False):
    check(kind in ("note", "folder") and isinstance(path, str) and path, "请选择笔记或文件夹")
    if kind == "folder":
        parts = files.new_path(path + "/check.md")[:-1]
        check(parts[0].casefold() != "attachments", "共享附件目录不能删除")
    else:
        parts = files.new_path(path)
    current = folder
    for part in parts[:-1]:
        current = current / part
        if restore:
            current.mkdir(exist_ok=True)
        _ordinary(current, True)
    return current / parts[-1]


def _tree(target, folder):
    """Do not silently omit hidden items, empty directories, or non-Markdown files."""
    stamps, todo = {}, [(target, folder)]
    while todo:
        name, is_dir = todo.pop()
        info = _ordinary(name, is_dir)
        stamps[name.relative_to(target).as_posix()] = files.stamp_of(info)
        if is_dir:
            with os.scandir(name) as children:
                for entry in children:
                    todo.append((name / entry.name, entry.is_dir(follow_symlinks=False)))
    return stamps


def _indexed_path(rel):
    # Same exclusions as the Markdown inventory, including hidden files.
    parts = Path(rel).parts
    return (rel.lower().endswith(".md") and not files.ARCHIVE.fullmatch(parts[-1])
            and not any(p.startswith(".") for p in parts)
            and not any(p.casefold() in files.SKIP_DIRS for p in parts[:-1]))


def _members(notes, kind, path):
    if kind == "note":
        return {oid for oid, item in notes.items() if item["path"] == path}
    return {oid for oid, item in notes.items() if item["path"].startswith(path + "/")}


def _rename(source, dest):
    # The app lock serializes web/AI writers. Never merge directories or replace a user's file.
    check(not os.path.lexists(dest), "原路径已被占用，请先移走同名文件或文件夹", 409)
    os.rename(source, dest)


class Trash:
    def __init__(self, app):
        self.app = app
        self.ws = app.ws
        self.root = self.ws.folder / BIN
        self.tickets = {}

    def _preview(self, payload):
        ws = self.ws
        kind = payload.get("kind")
        if kind == "note":
            oid = payload.get("id")
            check(isinstance(oid, str) and type(payload.get("base")) is int, "请提供笔记和修订标识")
            node = ws.entry(oid)["node"]
            check(node["rev"] == payload["base"], CHANGED, 409)
            path = node["path"]
        else:
            path = payload.get("path")
        target = _target(ws.folder, kind, path)
        stamps = _tree(target, kind == "folder")
        ids = _members(ws.notes, kind, path)
        paths = {ws.notes[oid]["path"]: oid for oid in ids}
        if kind == "folder":
            for rel, stamp in stamps.items():
                if stat.S_ISREG(stamp[5]) and _indexed_path(rel):
                    check(path + "/" + rel in paths,
                          "目录中有未同步或异常的 Markdown，请先同步目录并检查异常", 409)
        for name, oid in paths.items():
            rel = (ws.folder / name).relative_to(target).as_posix()
            record = ws.notes[oid]
            check(record["stamp"] == stamps.get(rel) and not record["pending"], CHANGED, 409)
        folders = sum(stat.S_ISDIR(s[5]) for s in stamps.values()) - int(kind == "folder")
        others = len(stamps) - int(kind == "folder") - folders - len(ids)
        # Count referring documents once, even before the next graph refresh.
        incoming = 0
        for oid, note in ws.notes.items():
            if ids and oid not in ids and note["refs"]:
                refs, _ = links.resolve(oid, note, ws.notes, ws.current, ws.history)
                incoming += any(ref["target"] in ids for ref in refs)
        info = dict(kind=kind, path=path, notes=len(ids), folders=folders, other=others,
                    examples=sorted(paths)[:5], incoming=incoming)
        signature = digest(dumps([info, sorted(ids), stamps]).encode())
        return info, signature, target, ids

    def _read(self, key):
        check(isinstance(key, str) and IDENT.fullmatch(key), "无效的回收站记录")
        slot = self.root / key
        _ordinary(self.root, True)
        _ordinary(slot, True)
        check({p.name for p in slot.iterdir()} == {"data", "entry.json"},
              "回收站记录不完整或包含未知文件，请检查目录", 409)
        meta = slot / "entry.json"
        _ordinary(meta, False)
        record = json.loads(meta.read_bytes())
        check(isinstance(record, dict) and record.get("id") == key
              and record.get("kind") in ("note", "folder")
              and isinstance(record.get("path"), str) and isinstance(record.get("deleted"), str)
              and all(type(record.get(k)) is int and record[k] >= 0 for k in ("notes", "folders", "other"))
              and isinstance(record.get("members"), str)
              and record.get("vault") == self.ws.store.id, "回收站记录异常", 409)
        _ordinary(slot / "data", record["kind"] == "folder")
        return record

    def _list(self):
        items = []
        skipped = 0
        if os.path.lexists(self.root):
            _ordinary(self.root, True)
            for slot in self.root.iterdir():
                if not IDENT.fullmatch(slot.name):
                    skipped += 1
                    continue
                try:
                    items.append(self._read(slot.name))
                except (Error, OSError, ValueError):
                    skipped += 1
                    logging.warning("跳过不完整的回收站记录 %s", slot.name)
        return dict(items=sorted(items, key=lambda x: x["deleted"], reverse=True), skipped=skipped)

    def _relocate(self, src, dst, record, restoring):
        """Prepare and validate the new catalog before making it visible to readers."""
        ws = self.ws
        _rename(src, dst)
        try:
            with ws.prepare(write_ids=False) as batch:
                ids = _members(batch["notes"], record["kind"], record["path"])
                if restoring:
                    check(digest(dumps(sorted(ids)).encode()) == record["members"],
                          "笔记 ID 冲突或内容异常，仍保留在回收站", 409)
                else:
                    check(not ids, CHANGED, 409)
                ws.publish(batch)
        except Exception:
            try:
                _rename(dst, src)
            except (Error, OSError) as exc:
                self.app.last_error = "文件位置已变化，请检查原目录和回收站后同步目录"
                raise Error(self.app.last_error, 409) from exc
            raise
        self.app._publish()
        recent = [oid for oid in self.app.recent if oid in ws.notes]
        if recent != self.app.recent:
            self.app.recent = recent
            try:
                atomic(self.app.recent_file, dumps(recent).encode())
            except OSError:
                logging.warning("最近阅读列表未能保存")

    def _issue(self, action, target, signature):
        ticket = uid("confirm")
        if len(self.tickets) >= 64:
            self.tickets.pop(next(iter(self.tickets)))
        self.tickets[ticket] = time.monotonic(), action, target, signature
        return ticket

    def _confirm(self, action, ticket):
        check(isinstance(ticket, str) and ticket in self.tickets, "请重新预览删除范围", 409)
        created, expected, target, signature = self.tickets.pop(ticket)
        check(action == expected, "确认操作不匹配，请重新预览", 409)
        check(time.monotonic() - created <= 600, "确认已过期，请重新预览", 409)
        return target, signature

    def _move(self, ticket):
        payload, signature = self._confirm("move", ticket)
        info, actual, target, ids = self._preview(payload)
        check(signature == actual, CHANGED, 409)
        self.root.mkdir(mode=0o700, exist_ok=True)
        _ordinary(self.root, True)
        record = dict(info, id=uid("tr"), deleted=now(), vault=self.ws.store.id,
                      members=digest(dumps(sorted(ids)).encode()))
        slot = self.root / record["id"]
        slot.mkdir(mode=0o700)
        # A crash before the rename leaves the source intact; afterwards the receipt exists.
        try:
            atomic(slot / "entry.json", dumps(record).encode())
            self._relocate(target, slot / "data", record, False)
        finally:
            if not os.path.lexists(slot / "data"):
                self._cleanup(slot)
        return record

    @staticmethod
    def _cleanup(slot):
        try:
            (slot / "entry.json").unlink(missing_ok=True)
            slot.rmdir()
        except OSError:
            logging.warning("未能清理空回收站记录 %s", slot.name)

    def _restore(self, key):
        record = self._read(key)
        slot, path, kind = self.root / key, record["path"], record["kind"]
        _tree(slot / "data", kind == "folder")
        target = _target(self.ws.folder, kind, path, restore=True)
        check(not self.ws.current[0].get(links.key(path)) or kind == "folder",
              "同名笔记已存在，请先核对目录", 409)
        self._relocate(slot / "data", target, record, True)
        self._cleanup(slot)
        return record

    def _purge_plan(self, scope):
        # A filtered/paginated list is never authoritative for "empty trash".
        clear = set(scope) == {"all"} and scope["all"] is True
        key = scope.get("id")
        check(clear or (set(scope) == {"id"} and isinstance(key, str) and IDENT.fullmatch(key)),
              "请明确选择一条回收站记录或清空全部")
        if os.path.lexists(self.root):
            _ordinary(self.root, True)
        if clear:
            keys = sorted(p.name for p in self.root.iterdir()) if self.root.exists() else []
            check(keys, "回收站已空", 409)
            check(all(IDENT.fullmatch(k) for k in keys), "回收站包含未知条目，请检查目录", 409)
        else:
            check(os.path.lexists(self.root / key), "回收站记录不存在", 404)
            keys = [key]

        plan, examples = {}, []
        notes = folders = other = 0
        for key in keys:
            record = self._read(key)
            slot = self.root / key
            folder = record["kind"] == "folder"
            stamps = _tree(slot / "data", folder)
            count = sum(stat.S_ISDIR(s[5]) for s in stamps.values())
            documents = sum(stat.S_ISREG(s[5]) and _indexed_path(rel)
                            for rel, s in stamps.items()) if folder else 1
            check(count == record["folders"] + int(folder) and documents == record["notes"] and
                  len(stamps) - count - documents == record["other"],
                  "回收站中的文件类型或数量与移入时不符，请检查目录", 409)
            plan[key] = (record, files.stamp_of((slot / "entry.json").lstat()), stamps)
            notes += record["notes"]
            folders += count
            other += record["other"]
            if len(examples) < 5:
                examples.append(record["path"])
        info = dict(items=len(plan), notes=notes, folders=folders, other=other,
                    examples=examples, path="" if clear else examples[0])
        return info, digest(dumps(plan).encode()), plan

    def _purge(self, ticket):
        scope, expected = self._confirm("purge", ticket)
        try:
            _, actual, plan = self._purge_plan(scope)
        except (Error, OSError, ValueError) as exc:
            raise Error(BIN_CHANGED, 409) from exc
        check(actual == expected, BIN_CHANGED, 409)
        # Never resolve the original path. Only remove enumerated children, then
        # their empty parents, keeping the receipt until the data is gone.
        removed = 0
        try:
            for key, (_, meta, stamps) in plan.items():
                slot = self.root / key
                for rel in reversed(stamps):
                    path = slot / "data" / rel
                    before = stamps[rel]
                    directory = stat.S_ISDIR(before[5])
                    current = files.stamp_of(_ordinary(path, directory))
                    if directory:
                        # Removing children changes directory timestamps and link counts.
                        check(current[:2] == before[:2], BIN_CHANGED, 409)
                        path.rmdir()
                    else:
                        check(current == before, BIN_CHANGED, 409)
                        path.unlink()
                receipt = slot / "entry.json"
                check(files.stamp_of(_ordinary(receipt, False)) == meta, BIN_CHANGED, 409)
                receipt.unlink()
                slot.rmdir()
                removed += 1
        except (Error, OSError) as exc:
            raise Error(f"删除中断，已彻底删除 {removed} 项。当前项可能只删除了部分文件，请检查回收站和目录权限", 409) from exc
        return dict(removed=removed)

    def call(self, name, payload):
        # Called exclusively under WorkspaceApp.lock. Never registered as an MCP tool.
        try:
            validate(self.ws.store.root)
            if name == "list":
                return self._list()
            if name == "folders":
                dirs = set()
                files.inventory(self.ws.folder, directories=dirs, errors={})
                return dict(items=sorted(d for d in dirs if d.split("/")[0].casefold() != "attachments"))
            check(not self.app.last_error, "请先同步目录", 409)
            if name == "preview":
                info, signature, _, _ = self._preview(payload)
                target = (dict(kind="note", id=payload["id"], base=payload["base"])
                          if info["kind"] == "note" else dict(kind="folder", path=info["path"]))
                return dict(info, ticket=self._issue("move", target, signature))
            if name == "move":
                return self._move(payload.get("ticket"))
            if name == "restore":
                return self._restore(payload.get("id"))
            if name == "purge-preview":
                info, signature, _ = self._purge_plan(payload)
                return dict(info, ticket=self._issue("purge", payload.copy(), signature))
            if name == "purge":
                check(set(payload) == {"ticket"}, "彻底删除只接受预览确认凭据")
                return self._purge(payload["ticket"])
            raise Error("未知回收站操作", 404)
        except (OSError, ValueError, RuntimeError) as exc:
            raise Error("文件已变化或无法访问，请同步目录并检查路径与权限", 409) from exc
