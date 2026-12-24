"""Markdown is authoritative. A catalog lookup never opens the graph."""
from contextlib import contextmanager
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from .. import knowledge
from ..store import Store, Error, atomic, check, digest, dumps, now, terms
from . import files, links

MARKER = ".thoughtflow-workspace.json"
LEGACY = "thoughtflow/workspace-0.2"
SCHEMA = "thoughtflow/workspace-0.2-files"


@dataclass(frozen=True)
class Write:
    id: str
    path: str
    stamp: tuple | None
    before: str | None
    data: bytes


def initialize(root):
    root = root.expanduser().resolve()
    project = Path(__file__).resolve().parents[2]
    check(not root.is_relative_to(project), "请在程序目录外新建测试库")
    check(not any((p / "vault" / "vault.json").exists() or (p / MARKER).exists()
                  for p in root.parents), "请勿在其他知识库内部初始化工作目录")
    check(not root.exists() or (root.is_dir() and not any(root.iterdir())),
          "只允许在新目录或空目录初始化，不能接管已有数据")
    store = Store(root)
    (root / "knowledge").mkdir()
    atomic(root / MARKER, dumps(dict(schema=SCHEMA, vault=store.id)).encode())


def document(path):
    try:
        data = json.loads(path.read_bytes())
    except (ValueError, RecursionError) as error:
        raise Error(f"{path.name} 无法读取，请核对工作目录", 409) from error
    check(isinstance(data, dict), f"{path.name} 格式无效", 409)
    return data


def validate(root, legacy=False):
    for path in (root / MARKER, root / "runtime", root / "vault", root / "knowledge",
                 root / "vault" / "vault.json"):
        check(path.exists() and path.resolve() == path, "缺少 0.2 工作区或目录已重定向，请检查 --root")
    marker = document(root / MARKER)
    vault = document(root / "vault" / "vault.json")
    check(marker.get("vault") and marker["vault"] == vault.get("vault_id")
          and vault.get("schema") == "thoughtflow/1", "工作目录与库号不匹配", 409)
    if marker.get("schema") == LEGACY:
        check(legacy, "旧版工作区请先离线运行 scripts/migrate_workspace.py 并完成备份", 409)
    else:
        check(marker.get("schema") == SCHEMA, "不支持的工作区格式", 409)
    return marker


def revision(path, sha):
    # Stable after backup and index loss, fits exactly in a JavaScript Number.
    return int(digest((path + "\0" + sha).encode())[:13], 16) + 1


def metadata(path, stamp, item, previous):
    title = Path(path).stem.strip()
    check(0 < len(title) <= 250, "笔记名应为 1 至 250 字")
    node = dict(id=item.id, path=path, title=title, sha=item.sha, rev=revision(path, item.sha),
                summary=" ".join(item.body[:512].split())[:240], modified=stamp[3] // 1_000_000)
    refs = links.references(item.body) if "[" in item.body else []
    return dict(path=path, stamp=stamp, node=node, previous=previous, refs=refs, pending=item.needs_id)


class Workspace:
    def __init__(self, root):
        root = root.expanduser().resolve()
        validate(root)
        self.store = Store(root, create=False)
        self.folder = root / "knowledge"
        self.snapshot = self.store.runtime / "workspace-graph.json"
        self.catalog = self.store.runtime / "catalog.sqlite"
        self.alias_file = self.store.runtime / "paths.json"
        self.aliases = document(self.alias_file) if self.alias_file.exists() else {}
        self.notes = {}
        self.errors = {}
        self.generation = 0
        self.ready = False
        self.current = links.index({}, False)
        self.history = links.index({}, True)
        self.on_change = None

    def entry(self, oid):
        note = self.notes.get(oid)
        check(note, "笔记不在当前工作目录中，请先同步目录", 404)
        return note

    def disk(self, path, pending=None):
        check(self.folder.resolve() == self.folder, "目录已重定向", 409)
        try:
            stamp = files.stamp_of(files.attributes(self.folder / path))
            raw = files.read(self.folder, path, stamp)
            return stamp, files.parse(raw, pending)
        except OSError as error:
            raise Error("笔记已移动、移除或不可读，请同步目录", 409) from error

    def read_note(self, note_id, *, latest=False):
        old = self.entry(note_id)
        path = old["path"]
        stamp, item = self.disk(path, note_id if old["pending"] else None)
        check(item.id == note_id, "笔记 ID 已变化，请同步目录", 409)
        if item.sha != old["node"]["sha"]:
            check(latest, "磁盘内容已变化，请同步目录", 409)
            self._index_one(path, stamp, item)
            old = self.notes[note_id]
        refs, _ = links.resolve(note_id, old, self.notes, self.current, self.history)
        return dict(id=note_id, rev=old["node"]["rev"], path=path, links=refs,
                    body=item.body.replace("\r\n", "\n"))

    def preview_links(self, note_id, path, body):
        if note_id:
            old = self.entry(note_id)
        else:
            files.new_path(path)
            old = dict(path=path, previous=[])
        result, _ = links.resolve(note_id, dict(old, refs=links.references(body)),
                                  self.notes, self.current, self.history)
        return [ref for ref in result if ref["target"] != note_id]

    def check_links(self, note_id, body, targets):
        resolved = {link["target"] for link in self.preview_links(note_id, None, body)}
        check(set(targets) <= resolved, "建议的链接无法唯一定位，请检查同名、旧路径或未闭合的代码块", 409)

    def plan(self, oid, path, body, base=0):
        check(isinstance(body, str) and "\0" not in body, "请填写有效的 Markdown 正文")
        if oid:
            old = self.entry(oid)
            node = old["node"]
            check(base == node["rev"], "版本已变化，请先对照新版", 409)
            stamp, item = self.disk(node["path"], oid if old["pending"] else None)
            check(item.id == oid and item.sha == node["sha"], "磁盘内容已变化，拒绝覆盖", 409)
            data = replace(item, needs_id=False).edited(body).bytes()
            return Write(oid, node["path"], stamp, item.sha, data)
        files.new_path(path)
        check(not self.current[0].get(links.key(path)), "已经存在同名笔记，请更换笔记名", 409)
        target = self.folder / path
        check(not target.exists() and not target.is_symlink(), "已经存在同名文件，请更换笔记名", 409)
        seed = files.parse(b"")
        return Write(seed.id, path, None, None, (seed.prefix + body.replace("\r\n", "\n")).encode())

    def _index_one(self, path, stamp, item):
        oid = item.id
        old = self.notes.get(oid)
        check(not old or old["path"] == path, "存在重复 ID", 409)
        if old and old["stamp"] == stamp and old["node"]["sha"] == item.sha:
            return
        record = metadata(path, stamp, item, old["previous"] if old else [])
        knowledge.update(self.catalog, [], [(record, terms(item.body))])
        if not old:
            for paths, names in ([self.current] if self.current is self.history else [self.current, self.history]):
                paths[links.key(path)].append(oid)
                names[links.key(Path(path).name)].append(oid)
        self.notes[oid] = record
        self.generation += 1
        if self.on_change:
            self.on_change(record["node"])

    def apply(self, plan):
        if not plan.stamp:
            files.create(self.folder, plan.path, plan.data)
        elif digest(plan.data) != plan.before:
            files.replace(self.folder, plan.path, plan.stamp, plan.before, plan.data)
        stamp, item = self.disk(plan.path)
        check(item.id == plan.id and item.sha == digest(plan.data), "写入后磁盘再次变化", 409)
        self._index_one(plan.path, stamp, item)
        return self.read_note(plan.id)

    def save_note(self, note_id, *, base, body):
        return self.apply(self.plan(note_id, None, body, base))

    def create_note(self, path, body):
        return self.apply(self.plan(None, path, body))

    @contextmanager
    def prepare(self, *, write_ids=True, rebuild=False):
        # Keep the expanded FTS token stream bounded even for large initial imports.
        with tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024, dir=self.store.runtime) as spool:
            yield self._collect(spool, write_ids, rebuild)

    def _collect(self, spool, write_ids, rebuild):
        """All directory errors abort before publication. No model calls or live index writes."""
        generation = self.generation
        validate(self.store.root)
        rebuild = rebuild or not self.catalog.exists()
        errors = {}
        stamps = files.inventory(self.folder, errors=errors)
        if self.ready:
            prior = self.notes.copy()
        else:
            try:
                prior = knowledge.load(self.catalog)
            except (sqlite3.DatabaseError, ValueError, TypeError, KeyError):
                prior, rebuild = {}, True
        old_paths = {entry["path"]: oid for oid, entry in prior.items()}
        old_paths.update(self.aliases.get("protected", {}))
        aliases = dict(self.aliases.get("moved", {}))
        notes, changed, seen = {}, {}, {}
        written = 0
        for path, stamp in stamps.items():
            try:
                last_id = old_paths.get(path)
                cached = prior.get(last_id)
                pending = last_id if cached and cached["pending"] else None
                if not rebuild and cached and stamp == cached["stamp"] and not (pending and write_ids):
                    oid, record = last_id, cached
                else:
                    raw = files.read(self.folder, path, stamp)
                    item = files.parse(raw, pending)
                    oid = item.id
                    older = prior.get(oid)
                    previous = set(aliases.get(oid, []))
                    if older and older["path"] != path:
                        previous.add(older["path"])
                    previous.discard(path)
                    record = metadata(path, stamp, item, sorted(previous))
            except (Error, OSError, UnicodeError, RecursionError, ValueError, OverflowError) as exc:
                errors[path] = str(exc)
                continue
            if oid in seen:
                errors[seen[oid]] = errors[path] = f"重复 ID {oid} · {seen[oid]} 与 {path}"
                notes.pop(oid, None)
                continue
            seen[oid] = path
            notes[oid] = record
            if record is not cached:
                offset = spool.tell()
                size = spool.write(terms(item.body).encode())
                changed[oid] = (record, offset, size)
        # Only assign IDs to healthy files and only for an explicit sync or startup.
        for oid, (record, _, _) in changed.items():
            if oid not in notes:
                continue
            path = record["path"]
            original = old_paths.get(path)
            if original and original != oid and original not in seen:
                errors[path] = f"原有 ID {original} 消失，请先核对"
                del notes[oid]
                continue
            if record["pending"] and write_ids:
                try:
                    stamp = record["stamp"]
                    item = files.parse(files.read(self.folder, path, stamp), oid)
                    files.replace(self.folder, path, stamp, item.sha, item.bytes())
                    stamp, saved = self.disk(path)
                    check(saved.sha == digest(item.bytes()), "写入后文件再次变化", 409)
                    record.update(metadata(path, stamp, saved, record["previous"]))
                    written += 1
                except (Error, OSError) as exc:
                    errors[path] = str(exc)
                    del notes[oid]
                    continue
            if record["previous"] or oid in aliases:
                aliases[oid] = record["previous"]
        protected = {path: old_paths[path] for path in errors if path in old_paths}
        updates = [value for oid, value in changed.items() if oid in notes]
        current = links.index(notes, False)
        history = links.index(notes, True) if any(n["previous"] for n in notes.values()) else current
        removed = prior.keys() - notes.keys()
        deleted = sum(prior[oid]["path"] not in errors for oid in removed)
        return dict(notes=notes, errors=errors, written=written, generation=generation,
                    aliases=dict(moved=aliases, protected=protected), rebuild=rebuild,
                    removed=removed, deleted=deleted, updates=updates, spool=spool,
                    current=current, history=history)

    def publish(self, batch):
        check(self.generation == batch["generation"], "同步期间笔记有变化，请重试", 409)
        removed, updates = batch["removed"], batch["updates"]

        def rows():
            for record, offset, size in updates:
                batch["spool"].seek(offset)
                yield record, batch["spool"].read(size).decode()

        if batch["rebuild"]:
            with tempfile.TemporaryDirectory(dir=self.store.runtime) as tmp:
                target = Path(tmp) / "catalog.sqlite"
                knowledge.update(target, [], rows(), reset=True)
                os.replace(target, self.catalog)
        else:
            check(self.catalog.exists(), "同步期间索引已移除，请重新同步", 409)
            if removed or updates:
                knowledge.update(self.catalog, removed, rows())
        if self.aliases != batch["aliases"]:
            atomic(self.alias_file, dumps(batch["aliases"]).encode())
            self.aliases = batch["aliases"]
        self.notes, self.errors = batch["notes"], batch["errors"]
        self.current, self.history = batch["current"], batch["history"]
        self.ready = True
        self.generation += 1
        return dict(notes=len(self.notes), changed=len(updates), removed=batch["deleted"],
                    written_ids=batch["written"], errors=self.problems())

    def problems(self):
        return [dict(path=p, reason=e) for p, e in self.errors.items()]

    def sync(self, **options):
        with self.prepare(**options) as batch:
            return self.publish(batch)

    def build(self):
        return dict(links.graph(self.notes, self.current, self.history),
                    vault=self.store.id, generated=now(), schema=2)

    def scan(self):
        """CLI/demo: explicit synchronization and Markdown-only graph generation."""
        result = self.sync()
        report = self.build()
        atomic(self.snapshot, dumps(report).encode())
        return dict(result, edges=len(report["edges"]), issues=len(report["issues"]))

    def graph(self):
        report = document(self.snapshot)
        check(report.get("schema") == 2 and report.get("vault") == self.store.id
              and all(isinstance(report.get(k), list) for k in ("nodes", "edges", "issues"))
              and isinstance(report.get("generated"), str), "图谱已失效，请刷新")
        ids = {n["id"] for n in report["nodes"] if isinstance(n["path"], str)
               and isinstance(n["sha"], str) and isinstance(n["title"], str)}
        check(len(ids) == len(report["nodes"]) and all(
            e["source"] in ids and e["target"] in ids and e["kind"] in ("ai", "markdown")
            and (e["kind"] == "markdown" or isinstance(e.get("reason"), str) and e["reason"].strip())
            for e in report["edges"]), "图谱关系无效")
        check(all(isinstance(i, dict) and i.get("source") in ids and i.get("reason") in
                  ("ambiguous", "moved", "missing") and isinstance(i.get("candidates", []), list)
                  for i in report["issues"]) and isinstance(report.get("inference", {}), dict),
              "图谱问题记录无效")
        for i, n in enumerate(report["nodes"]):
            current = self.notes.get(n["id"])
            if current and current["node"]["rev"] == n.get("rev"):
                report["nodes"][i] = current["node"]
        return report

    def search(self, text, limit=60):
        if not self.catalog.exists():
            return []
        hits = knowledge.search(self.catalog, text, limit)
        # Supply match context for late hits without keeping a second plaintext body.
        words = text.strip().casefold()
        for hit in hits:
            if not words or words in hit["title"].casefold() or words in hit["summary"].casefold():
                continue
            try:
                _, item = self.disk(hit["path"])
                if item.sha != hit["sha"]:
                    continue
                pos = item.body.casefold().find(words)
                if pos >= 0:
                    hit["summary"] = item.body[max(0, pos-45):pos+max(135, len(words))]
            except (Error, OSError):
                continue
        return hits
