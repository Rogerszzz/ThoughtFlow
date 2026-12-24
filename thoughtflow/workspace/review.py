"""Local-only review queue. An MCP proposal never creates or updates a working file."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3

from ..knowledge import field
from ..store import Error, check, digest, dumps, now, uid
from . import files, links

DATABASE = "reviews.sqlite"
MAX_DRAFT = 120_000
MAX_REVIEW = 1_200_000
STATES = ("pending", "approved", "rejected")
SCHEMA = """
CREATE TABLE IF NOT EXISTS owner (singleton INTEGER PRIMARY KEY CHECK (singleton=1), vault TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS drafts (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, source TEXT NOT NULL,
    client TEXT NOT NULL, request_id TEXT, fingerprint TEXT NOT NULL, created TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending', payload TEXT NOT NULL, decided TEXT, comment TEXT, result TEXT,
    UNIQUE(client,request_id));
CREATE INDEX IF NOT EXISTS queue ON drafts(state,created);
CREATE TABLE IF NOT EXISTS requests (
    client TEXT, number TEXT, draft TEXT NOT NULL, PRIMARY KEY(client,number));
INSERT OR IGNORE INTO requests SELECT client,request_id,id FROM drafts WHERE request_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS writes (
    draft TEXT PRIMARY KEY, operation TEXT UNIQUE, target TEXT, path TEXT,
    before_sha TEXT, after_sha TEXT, comment TEXT);
CREATE TABLE IF NOT EXISTS memory (
    key TEXT PRIMARY KEY, rev INTEGER NOT NULL, body TEXT NOT NULL, updated TEXT NOT NULL);
"""


def check_db(db, vault):
    check(db.execute("SELECT vault FROM owner WHERE singleton=1").fetchone()[0] == vault,
          "审核记录与当前库不匹配", 409)


def backup_reviews(runtime, dest, vault):
    source = runtime / DATABASE
    if not source.exists() and not source.is_symlink():
        return
    check(not source.is_symlink() and source.is_file() and source.stat().st_nlink == 1,
          "审核记录不是独立文件")
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as before, \
            closing(sqlite3.connect(dest / DATABASE)) as after:
        check_db(before, vault)
        before.backup(after)
        check(after.execute("PRAGMA quick_check").fetchone() == ("ok",), "审核记录校验失败")


def combined(before, addition):
    separator = "" if not before or before.endswith("\n\n") else "\n" if before.endswith("\n") else "\n\n"
    return before + separator + addition


def text(value, limit=MAX_REVIEW):
    check(isinstance(value, str) and value.strip() and len(value) <= limit and "\0" not in value,
          f"正文不能为空，最多 {limit} 字")
    value = value.replace("\r\n", "\n")
    check("\r" not in value, "请使用 LF 或 CRLF 换行")
    return value


class Reviews:
    def __init__(self, app):
        self.app = app
        self.ws = app.ws
        self.path = self.ws.store.runtime / DATABASE
        self.token = uid("reviews")
        with self.connection(create=True) as db:
            self.pending = self.counts(db)["pending"]

    @contextmanager
    def connection(self, create=False):
        check(not self.path.is_symlink() and (not self.path.exists() or
              (self.path.is_file() and self.path.stat().st_nlink == 1)), "无效审核记录路径")
        with closing(sqlite3.connect(self.path)) as db, db:
            if create:
                db.executescript(SCHEMA)
                db.execute("INSERT OR IGNORE INTO owner VALUES (1,?)", (self.ws.store.id,))
            check_db(db, self.ws.store.id)
            db.row_factory = sqlite3.Row
            yield db

    @staticmethod
    def counts(db):
        counts = dict.fromkeys(STATES, 0)
        counts.update(dict(db.execute("SELECT state,count(*) FROM drafts GROUP BY state")))
        counts["memory"] = db.execute("SELECT count(*) FROM memory").fetchone()[0]
        return counts

    def changed(self):
        with self.connection() as db:
            self.pending = self.counts(db)["pending"]
        self.token = uid("reviews")

    def memory(self, key="", limit=20, offset=0):
        with self.connection() as db:
            return [dict(row) for row in db.execute(
                "SELECT key,rev,body,updated FROM memory WHERE ?='' OR key=? "
                "ORDER BY updated DESC,key LIMIT ? OFFSET ?", (key, key, limit, offset))]

    def existing_examples(self):
        # Reopening the built-in exercise after approval must not depend on current note revisions.
        with self.connection() as db:
            rows = db.execute("SELECT id, request_id, state FROM drafts WHERE client='demo'")
            return {r["request_id"]: dict(draft_id=r["id"], state=r["state"], reused=True) for r in rows}

    def find_similar(self, path):
        title = Path(path).stem
        key = links.key(title)
        exact = [self.app.brief(self.ws.entry(oid)["node"])
                 for oid in sorted(self.ws.current[1].get(key, ()))[:5]]
        ids = {n["id"] for n in exact}
        hits = self.ws.search(title[:150], limit=5)
        return (exact + [dict(id=h["id"], path=h["path"], rev=h["rev"])
                         for h in hits if h["id"] not in ids])[:5]

    def link_text(self, note, target_ids):
        already = {item["target"] for item in note["links"]}
        check(note["id"] not in target_ids and not already.intersection(target_ids),
              "请排除自身和已有引用")
        targets = []
        for target in target_ids:
            other = self.ws.read_note(target)
            stem = other["path"][:-3]
            check(not any(c in stem for c in "[]|#\r\n"), "目标路径含双链保留字符")
            targets.append(f"- [[/{stem}|{Path(stem).name}]]")
        addition = "## 相关笔记\n\n" + "\n".join(targets) + "\n"
        self.ws.check_links(note["id"], combined(note["body"], addition), target_ids)
        return addition

    def propose(self, client, kind, args):
        """Called only after the transport has validated the scope and the input schema."""
        args = dict(args)
        request = args.pop("request_id", None)
        fingerprint = digest(dumps([kind, args]).encode())
        with self.connection() as db:
            if request:
                prior = db.execute("SELECT d.* FROM drafts d JOIN requests r ON r.draft=d.id "
                                   "WHERE r.client=? AND r.number=?",
                                   (client["id"], request)).fetchone()
                if prior:
                    check(prior["fingerprint"] == fingerprint, "同一 request_id 已用于其他内容", 409)
                    return dict(draft_id=prior["id"], state=prior["state"], reused=True)
            prior = db.execute("SELECT id FROM drafts WHERE client=? AND state='pending' AND fingerprint=?",
                               (client["id"], fingerprint)).fetchone()
            if prior:
                if request:
                    db.execute("INSERT INTO requests VALUES(?,?,?)", (client["id"], request, prior[0]))
                return dict(draft_id=prior[0], state="pending", reused=True)
            check(self.pending < 500, "待审核队列已满，请先处理草稿", 409)
            if "content" in args:
                args["content"] = text(args["content"], 4000 if kind == "memory" else MAX_DRAFT)
            similar = []
            if kind == "note":
                path = args["path"]
                files.new_path(path)
                title = Path(path).stem
                similar = self.find_similar(path)
                conflict = next(iter(self.ws.current[0].get(links.key(path), ())), None)
                if conflict:
                    raise Error(f"目标已有笔记，请 read_note 后使用 propose_update · {conflict}", 409)
                for row in db.execute("SELECT payload FROM drafts WHERE kind='note' AND state='pending'"):
                    check(links.key(json.loads(row[0])["path"]) != links.key(path), "此路径已有待审核新建建议", 409)
            elif kind == "memory":
                title = args["key"] = field(args["key"], 80)
                match = self.memory(title)
                check(args["base_rev"] == (match[0]["rev"] if match else 0), "记忆已经更新，请重新读取", 409)
                check(not match or match[0]["body"] != args["content"], "该记忆没有变化")
            else:
                doc = self.ws.read_note(args["note_id"])
                check(doc["rev"] == args["base_rev"], "原笔记已经更新，请重新读取后提交", 409)
                args["path"] = doc["path"]
                title = Path(doc["path"]).stem
                if kind == "links":
                    args["content"] = self.link_text(doc, args["target_ids"])
                elif args["mode"] == "replace":
                    check(doc["body"] != args["content"], "替换内容和原文相同")
                else:
                    check(args["content"].strip() not in doc["body"], "笔记已包含该段落")
                text(args["content"] if args.get("mode") == "replace"
                     else combined(doc["body"], args["content"]))
            draft_id = uid("rv")
            db.execute("INSERT INTO drafts(id,kind,title,source,client,request_id,fingerprint,created,payload)"
                       " VALUES(?,?,?,?,?,?,?,?,?)", (draft_id, kind, title, client["name"], client["id"],
                                                       request, fingerprint, now(), dumps(args)))
            if request:
                db.execute("INSERT INTO requests VALUES(?,?,?)", (client["id"], request, draft_id))
        self.changed()
        return dict(draft_id=draft_id, state="pending", similar=similar,
                    message="已提交到「草稿审核」。尚未收录，只有用户可以批准。")

    def listing(self, p):
        state = p.get("state", "pending")
        check(state in (*STATES, "memory"), "无效列表")
        offset = p.get("offset", 0)
        check(type(offset) is int and 0 <= offset <= 10_000_000, "无效位置")
        with self.connection() as db:
            counts = self.counts(db)
            if state == "memory":
                items = self.memory(limit=30, offset=offset)
            else:
                rows = db.execute("SELECT id,kind,title,source,created,state,decided,payload FROM drafts "
                                  "WHERE state=? ORDER BY coalesce(decided,created) DESC,rowid DESC LIMIT 30 OFFSET ?",
                                  (state, offset))
                items = []
                for row in rows:
                    item = dict(row)
                    args = json.loads(item.pop("payload"))
                    items.append(dict(item, reason=args["reason"], path=args.get("path"), mode=args.get("mode")))
            return dict(counts=counts, items=items, offset=offset)

    def detail(self, row, merge_id=None):
        args = json.loads(row["payload"])
        kind = row["kind"]
        info = dict(id=row["id"], kind=kind, state=row["state"], title=row["title"], source=row["source"],
                    created=row["created"], decided=row["decided"], comment=row["comment"], proposal=args)
        if row["state"] != "pending":
            return dict(info, result=json.loads(row["result"]) if row["result"] else None)
        check(not merge_id or kind == "note", "只能合并新笔记建议")
        path, before, rev, content = args.get("path"), "", 0, args["content"]
        target = merge_id or args.get("note_id")
        stale = False
        if kind == "memory":
            current = self.memory(args["key"])
            if current:
                before, rev = current[0]["body"], current[0]["rev"]
        elif target:
            doc = self.ws.read_note(field(target, 40), latest=True)
            path, before, rev = doc["path"], doc["body"], doc["rev"]
            if kind == "links":
                content = self.link_text(doc, args["target_ids"])
                stale = content != args["content"]
            if args.get("mode") != "replace":
                content = combined(before, content)
        if kind == "note":
            info["similar"] = self.find_similar(args["path"])
        else:
            stale |= rev != args["base_rev"]
        check(len(before) <= MAX_REVIEW and len(content) <= MAX_REVIEW, "目标过长，请在外部编辑器合并")
        # Recompute on every decision. A second tab, editor or renamed link target invalidates the preview.
        ticket = digest(dumps([row["id"], target, path, rev, before, content]).encode())
        return dict(info, before=before, after=content, target=target, path=path, rev=rev,
                    ticket=ticket, stale=stale)

    @staticmethod
    def receipt(write, note):
        return dict(id=write["target"], path=note["path"], rev=note["rev"],
                    operation=write["operation"], before_sha=write["before_sha"],
                    after_sha=write["after_sha"])

    def recover(self, draft=None):
        """An interrupted approval may only finish the exact bytes previously approved."""
        completed = {}
        with self.connection() as db:
            rows = db.execute("SELECT * FROM writes WHERE ? IS NULL OR draft=?", (draft, draft)).fetchall()
            for write in rows:
                target = write["target"]
                current = self.ws.notes.get(target)
                path = current["path"] if current else write["path"]
                try:
                    stamp, item = self.ws.disk(path, target)
                except (Error, OSError):
                    # A missing path might be a completed write followed by an external move.
                    # Never forget that intent until a complete sync has looked for its ID.
                    if (draft is None and not self.ws.errors and current is None and
                            write["before_sha"] is None and not (self.ws.folder / path).exists()):
                        db.execute("DELETE FROM writes WHERE draft=?", (write["draft"],))
                    continue
                if item.id == target and item.sha == write["after_sha"]:
                    if path in self.ws.errors:
                        continue
                    if not current or current["node"]["sha"] != item.sha:
                        self.ws._index_one(path, stamp, item)
                    result = self.receipt(write, self.ws.entry(target)["node"])
                    db.execute("UPDATE drafts SET state='approved',comment=?,decided=?,result=? "
                               "WHERE id=? AND state='pending'",
                               (write["comment"], now(), dumps(result), write["draft"]))
                    completed[write["draft"]] = result
                elif item.sha != write["before_sha"]:
                    continue
                db.execute("DELETE FROM writes WHERE draft=?", (write["draft"],))
        if completed:
            self.changed()
        return completed

    def call(self, action, p):
        if action == "list":
            return self.listing(p)
        if action == "references":
            links_in_body = self.ws.preview_links(p.get("target"), p.get("path"), text(p.get("body")))
            return dict(links=links_in_body)
        if action == "forget":
            with self.connection() as db:
                changed = db.execute("DELETE FROM memory WHERE key=? AND rev=?",
                                     (field(p.get("key"), 80), p.get("rev")))
                check(changed.rowcount, "记忆已更新，请重新核对", 409)
            self.changed()
            return {}
        draft = field(p.get("id"), 40)
        recovered = self.recover(draft)
        if action == "approve" and draft in recovered:
            return dict(state="approved", result=recovered[draft])
        with self.connection() as db:
            row = db.execute("SELECT * FROM drafts WHERE id=?", (draft,)).fetchone()
            check(row, "草稿不存在", 404)
            if action == "detail":
                try:
                    return self.detail(row, p.get("merge_id"))
                except (Error, OSError) as exc:
                    return dict(id=row["id"], kind=row["kind"], title=row["title"], source=row["source"],
                                proposal=json.loads(row["payload"]), state=row["state"], created=row["created"],
                                blocked=str(exc))
            check(row["state"] == "pending", "这条草稿已经处理，请刷新", 409)
            comment = field(p.get("comment", ""), 500, True)
            result = None
            if action == "approve":
                check(self.app.synced is not None and not self.app.last_error, "请先修复工作区同步错误", 409)
                check(not db.execute("SELECT 1 FROM writes WHERE draft=?", (draft,)).fetchone(),
                      "上次写入后文件再次变化，请人工核对并同步，勿重复追加", 409)
                preview = self.detail(row, p.get("merge_id"))
                check(p.get("ticket") == preview["ticket"], "预览已过期，请重新核对最新内容", 409)
                check(not preview["stale"] or p.get("confirmed") is True, "请先核对原文变化", 409)
                kind = preview["kind"]
                body = text(p.get("body", preview["after"]), 4000 if kind == "memory" else MAX_REVIEW)
                check(body != preview["before"], "正文没有变化")
                if kind == "memory":
                    key = preview["title"]
                    # Never reuse a revision after removing and later re-adding the same preference.
                    history = db.execute("SELECT count(*) FROM drafts WHERE kind='memory' "
                                         "AND state='approved' AND title=?", (key,)).fetchone()[0]
                    rev = max(preview["rev"], history) + 1
                    db.execute("INSERT OR REPLACE INTO memory VALUES(?,?,?,?)", (key, rev, body, now()))
                    result = dict(key=key, rev=rev, body=body)
                else:
                    if kind == "links":
                        self.ws.check_links(preview["target"], body, preview["proposal"]["target_ids"])
                    plan = self.ws.plan(preview["target"], p.get("path", preview["path"]), body, preview["rev"])
                    db.execute("INSERT INTO writes VALUES(?,?,?,?,?,?,?)",
                               (draft, uid("op"), plan.id, plan.path, plan.before, digest(plan.data), comment))
                    db.commit()  # Intent is durable before the file is created or replaced.
                    write = db.execute("SELECT * FROM writes WHERE draft=?", (draft,)).fetchone()
                    try:
                        note = self.ws.apply(plan)
                    except Error as exc:
                        if isinstance(exc.__cause__, FileExistsError) and not plan.stamp:
                            db.execute("DELETE FROM writes WHERE draft=?", (draft,))
                            db.commit()  # Exclusive creation failed before any file was written.
                        raise
                    result = self.receipt(write, note)
                state = "approved"
            else:
                check(action == "reject", "未知审核操作", 404)
                state = "rejected"
            db.execute("DELETE FROM writes WHERE draft=?", (draft,))
            db.execute("UPDATE drafts SET state=?,comment=?,decided=?,result=? WHERE id=?",
                       (state, comment, now(), dumps(result) if result else None, row["id"]))
        self.changed()
        return dict(state=state, result=result)
