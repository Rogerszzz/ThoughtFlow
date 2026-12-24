"""One explicit Markdown working tree backed by the original immutable Store."""
from dataclasses import dataclass
import json
from pathlib import Path
import time

from ..knowledge import query
from ..store import Store, Error, atomic, check, digest, dumps
from . import files, links

MARKER = ".thoughtflow-workspace.json"
SCHEMA = "thoughtflow/workspace-0.2"


@dataclass(frozen=True)
class _Edit:
    id: str
    path: str
    rev: int
    sha: str
    body: str


def initialize(root: Path) -> None:
    """Never infer a working tree from an existing production vault."""
    root = root.expanduser().resolve()
    project = Path(__file__).resolve().parents[2]
    check(not root.is_relative_to(project), "请在程序目录外新建测试库")
    check(not any((p / "vault" / "vault.json").exists() or (p / MARKER).exists()
                  for p in root.parents), "请勿在其他知识库内部初始化工作目录")
    check(not root.exists() or (root.is_dir() and not any(root.iterdir())),
          "只允许在新目录或空目录初始化，不能接管已有数据")
    store = Store(root)
    (root / "knowledge").mkdir()
    atomic(root / MARKER, dumps({"schema": SCHEMA, "vault": store.id}).encode())


def _document(path: Path) -> dict:
    try:
        data = json.loads(path.read_bytes())
    except (ValueError, RecursionError) as error:
        raise Error(f"{path.name} 无法读取，请核对工作目录", 409) from error
    check(isinstance(data, dict), f"{path.name} 格式无效", 409)
    return data


def _validate(root: Path) -> None:
    for path in (root / MARKER, root / "runtime", root / "vault", root / "knowledge",
                 root / "vault" / "vault.json", root / "vault" / "commits"):
        check(path.exists() and path.resolve() == path, "缺少 0.2 工作区或目录已重定向，请检查 --root")
    marker = _document(root / MARKER)
    vault = _document(root / "vault" / "vault.json")
    check(marker.get("schema") == SCHEMA and marker.get("vault")
          and marker["vault"] == vault.get("vault_id"),
          "工作目录与历史库不匹配", 409)


def _prior(tx, note_id):
    old = tx.get(note_id)
    meta = old.get("workspace")
    check(meta and old.get("format") == "md", "发现其他来源的笔记，请使用独立测试库", 409)
    check(meta["sha"] == digest((meta["prefix"] + old["body"]).encode()),
          "版本记录在工作目录外发生了修改，请先核对", 409)
    return {"rev": old["rev"], "path": meta["path"], "sha": meta["sha"],
            "previous": meta["previous"]}


def _project(tx, path, item, prior, refs):
    sha = digest(item.bytes())
    previous = prior["previous"] if prior else []
    rev = prior["rev"] if prior else 0
    if prior and prior["path"] != path:
        previous = sorted((set(previous) | {prior["path"]}) - {path})
    if not prior or (path, sha) != (prior["path"], prior["sha"]):
        metadata = dict(path=path, prefix=item.prefix, sha=sha, previous=previous)
        # A filesystem change records a version only. Do not start AI or grant access.
        record = tx.put("note", Path(path).stem, oid=item.id, base=rev, format="md",
                        body=item.body, workspace=metadata, tags=[], question="",
                        blocks=[], attachments={})
        rev = record["rev"]
    return dict(path=path, previous=previous, rev=rev, sha=sha, refs=refs)


class Workspace:
    def __init__(self, root: Path):
        root = root.expanduser().resolve()
        _validate(root)
        self.store = Store(root, create=False)
        self.folder = root / "knowledge"
        self.snapshot = self.store.runtime / "workspace-graph.json"
        self._cache = {}

    def _lookup(self, note_id):
        with self.store.tx() as tx:
            check(any(node["id"] == note_id for node in self.snapshot_data(tx)["nodes"]),
                  "笔记不在当前工作目录中", 404)
            return _prior(tx, note_id)

    def read_note(self, note_id):
        """Return editable text only when disk and the last successful scan agree."""
        _validate(self.store.root)
        prior = self._lookup(note_id)
        path = prior["path"]
        try:
            stamp = files.stamp_of(files.checked_path(self.folder, path).lstat())
            raw = files.read(self.folder, path, stamp)
        except FileNotFoundError as error:
            raise Error("笔记已移动或移除，请先重新扫描", 409) from error
        check(digest(raw) == prior["sha"], "磁盘内容已变化，请重新扫描", 409)
        return dict(id=note_id, rev=prior["rev"], path=path,
                    body=files.parse(raw).body.replace("\r\n", "\n"))

    def save_note(self, note_id, *, base, body):
        """Optimistic body edit for a local editor. The caller keeps the draft on conflict."""
        prior = self._lookup(note_id)
        check(prior["rev"] == base, "版本已变化，请先对照新版", 409)
        edit = _Edit(note_id, prior["path"], base, prior["sha"], body)
        self._sync(None, edit)
        return self.read_note(note_id)

    @property
    def indexed_stamps(self):
        return {p: entry[0] for p, entry in self._cache.items()}

    def preview_links(self, note_id, path, body):
        """Resolve just this draft with the same aliases as the published graph."""
        refs = links.references(body)
        if not refs:
            return []
        notes = {oid: dict(n, refs=[]) for _, oid, n in self._cache.values()}
        if note_id:
            check(note_id in notes, "原笔记不在当前知识库", 409)
            notes[note_id]["refs"] = refs
        else:
            files.new_path(path)
            note_id = "draft"
            notes[note_id] = dict(path=path, previous=[], rev=0, refs=refs)
        nodes = links.graph(notes)["nodes"]
        node = next(n for n in nodes if n["id"] == note_id)
        return [link for link in node["links"] if link["target"] != note_id]

    def check_links(self, note_id, body, targets):
        resolved = {link["target"] for link in self.preview_links(note_id, None, body)}
        check(set(targets) <= resolved, "建议的链接无法唯一定位，请检查同名、旧路径或未闭合的代码块", 409)

    def create_note(self, path, body):
        """Create only on explicit save. Never replace a path supplied by the editor."""
        _validate(self.store.root)
        files.new_path(path)
        check(isinstance(body, str) and "\0" not in body, "请填写有效的 Markdown 正文")
        check(not any(links.key(path) == links.key(p) for p in self._cache),
              "已经存在同名笔记，请更换笔记名", 409)
        check(files.inventory(self.folder) == self.indexed_stamps, "目录已变化，请先刷新", 409)
        # Don't let a newly created file run into the lost-ID guard after writing.
        active = {oid for _, oid, _ in self._cache.values()}
        with self.store.tx() as tx:
            for row in tx.all("SELECT id FROM idx.heads WHERE kind='note'"):
                if row["id"] not in active:
                    check(_prior(tx, row["id"])["path"] != path,
                          "该路径有已移除的历史笔记，请使用新名称", 409)
        seed = files.parse(b"")
        data = (seed.prefix + body.replace("\r\n", "\n")).encode()
        files.create(self.folder, path, data)
        self.scan()
        return self.read_note(seed.id)

    def _prepare(self, stamps, edit):
        # Validate the whole batch before writing IDs, including duplicate copies
        # at different paths. Cached entries contain no document bodies.
        used, pending, notes = {}, {}, {}
        if edit:
            check(edit.path in stamps, "笔记已移动或移除，请先重新扫描", 409)
        for path, stamp in sorted(stamps.items()):
            cached = self._cache.get(path)
            editing = edit and edit.path == path
            if cached and cached[0] == stamp and not editing:
                _, oid, note = cached
                notes[oid] = note
            else:
                try:
                    raw = files.read(self.folder, path, stamp)
                    if editing:
                        check(digest(raw) == edit.sha, "磁盘内容已变化，拒绝覆盖", 409)
                    item = files.parse(raw)
                    if editing:
                        check(item.id == edit.id, "磁盘上的笔记 ID 已变化", 409)
                        item = item.edited(edit.body)
                    check(not edit or not item.needs_id, "发现新笔记，请先重新扫描", 409)
                    check(0 < len(Path(path).stem.strip()) <= 250, "笔记名应为 1 至 250 字")
                    refs = links.references(item.body)
                except Error as error:
                    raise Error(f"{path} · {error}", error.status) from error
                oid = item.id
                pending[path] = (item, refs)
            check(oid not in used, f"重复 ID {oid} · {used.get(oid)} 与 {path}", 409)
            used[oid] = path
        return pending, notes

    def scan(self, stamps=None):
        """Publish new revisions only for changed content or paths."""
        return self._sync(stamps, None)

    def _sync(self, stamps, edit):
        _validate(self.store.root)
        stamps = files.inventory(self.folder) if stamps is None else dict(stamps)
        pending, notes = self._prepare(stamps, edit)
        written = 0
        with self.store.tx() as tx:
            heads = {row["id"]: row["rev"] for row in
                     tx.all("SELECT id,rev FROM idx.heads WHERE kind='note'")}
            if edit:
                check(heads.get(edit.id) == edit.rev, "版本已变化，请先对照新版", 409)
            previous = {}
            for _, oid, cached in self._cache.values():
                if heads.get(oid) == cached["rev"]:
                    previous[oid] = cached
            for oid in heads.keys() - previous.keys():
                previous[oid] = _prior(tx, oid)
            for oid, cached in notes.items():
                check(cached["rev"] == heads.get(oid), "版本已被其他进程修改，请重新扫描", 409)
            # An old path is free to reuse if the original ID moved elsewhere.
            active = set(notes) | {item.id for item, _ in pending.values()}
            absent = {n["path"]: oid for oid, n in previous.items() if oid not in active}
            for path, (item, _) in pending.items():
                if item.id not in previous:
                    check(path not in absent, f"{path} 原有 ID {absent.get(path)} 消失，请先核对", 409)
            for path, (item, refs) in pending.items():
                if item.needs_id or (edit and edit.path == path and digest(item.bytes()) != item.sha):
                    try:
                        files.replace(self.folder, path, stamps[path], item.sha, item.bytes())
                    except Error as error:
                        raise Error(f"{path} · {error}", error.status) from error
                    written += int(item.needs_id)
                    stamps[path] = files.stamp_of((self.folder / path).lstat())
                    check(files.read(self.folder, path, stamps[path]) == item.bytes(),
                          f"{path} 写入后内容再次改变，请重试", 409)
                notes[item.id] = _project(tx, path, item, previous.get(item.id), refs)
            check(files.inventory(self.folder) == stamps, "扫描期间目录变化，请重试", 409)
            revisions = len(tx.changes)
            seq = tx.seq + int(bool(revisions))
            report = links.graph(notes)
            report.update(vault=self.store.id, sequence=seq)
        # This is a disposable projection. If a crash leaves it stale, the
        # sequence check in snapshot_data requires a fresh scan.
        atomic(self.snapshot, dumps(report).encode())
        self._cache = {n["path"]: (stamps[n["path"]], oid, n) for oid, n in notes.items()}
        return dict(notes=len(notes), edges=len(report["edges"]), issues=len(report["issues"]),
                    written_ids=written, revisions=revisions, sequence=seq)

    def snapshot_data(self, tx):
        check(self.snapshot.is_file(), "请先运行 workspace scan")
        report = _document(self.snapshot)
        check(report.get("vault") == self.store.id and report.get("sequence") == tx.seq
              and all(isinstance(report.get(k), list) for k in ("nodes", "edges", "issues")),
              "索引已过期，请重新扫描", 409)
        return report

    def graph(self):
        with self.store.tx() as tx:
            return self.snapshot_data(tx)

    def search(self, text, limit=60):
        with self.store.tx() as tx:
            paths = {n["id"]: n["path"] for n in self.snapshot_data(tx)["nodes"]}
            found = []
            offset = 0
            while len(found) < limit:
                batch = query(tx, text, kind="note", limit=100, offset=offset)
                found.extend(dict(hit, path=paths[hit["id"]]) for hit in batch if hit["id"] in paths)
                if len(batch) < 100:
                    break
                offset += len(batch)
            return found[:limit]

    def watch(self, interval, emit, *, sleep=time.sleep):
        """Poll file metadata, debounce saves, and rescan after startup or recovery."""
        observed = synced = None
        last_error = None
        while True:
            try:
                current = files.inventory(self.folder)
                if current != synced and current == observed:
                    result = self.scan(current)
                    synced = self.indexed_stamps
                    last_error = None
                    emit(result)
                observed = current
            except (Error, OSError) as error:
                observed = synced = None
                if str(error) != last_error:
                    last_error = str(error)
                    emit({"error": last_error})
            sleep(interval)
