"""Disposable current-file catalog and full-text index. No journal of note versions."""
from contextlib import contextmanager, closing
import json
import sqlite3
import sys

from .store import check, terms, dumps

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes(id TEXT PRIMARY KEY, meta TEXT, modified INTEGER);
CREATE INDEX IF NOT EXISTS newest ON notes(modified DESC);
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(title,content);
"""


def field(s, maxlen=250, optional=False):
    check(isinstance(s, str) and len(s) <= maxlen and (optional or s.strip()),
          f'请填写有效内容，长度不超过 {maxlen} 字')
    return s.strip()


@contextmanager
def connection(path):
    check(not path.is_symlink() and (not path.exists() or path.stat().st_nlink == 1), "无效索引文件")
    with closing(sqlite3.connect(path)) as db, db:
        yield db


def load(path):
    if not path.exists():
        return {}
    with connection(path) as db:
        cache = {}
        def shared(row):
            return {sys.intern(key): value for key, value in row.items()}

        for meta, in db.execute("SELECT meta FROM notes"):
            entry = json.loads(meta, object_hook=shared)
            entry["path"] = entry["node"]["path"]
            entry["stamp"] = tuple(entry["stamp"])
            cache[entry["node"]["id"]] = entry
        return cache


def update(path, removed, updates, reset=False):
    with connection(path) as db:
        if reset or not db.execute("SELECT 1 FROM sqlite_master WHERE name='notes'").fetchone():
            db.executescript(SCHEMA)
        for oid in removed:
            db.execute("DELETE FROM fts WHERE rowid=(SELECT rowid FROM notes WHERE id=?)", (oid,))
            db.execute("DELETE FROM notes WHERE id=?", (oid,))
        for item, content in updates:
            node = item["node"]
            row = db.execute("INSERT INTO notes VALUES(?,?,?) ON CONFLICT(id) DO UPDATE "
                             "SET meta=excluded.meta,modified=excluded.modified RETURNING rowid",
                             (node["id"], dumps(item), node["modified"])).fetchone()
            db.execute("INSERT OR REPLACE INTO fts(rowid,title,content) VALUES(?,?,?)",
                       (row[0], terms(node["title"]), content))


def search(path, text, limit):
    words = field(text, 150, True)
    tokens = list(dict.fromkeys(terms(words).split()))
    sql = "SELECT meta FROM notes "
    args = []
    if tokens:
        sql += "JOIN fts ON fts.rowid=notes.rowid WHERE fts MATCH ? ORDER BY bm25(fts,5,1),modified DESC"
        args.append(" AND ".join('"'+t+'"' for t in tokens))
    else:
        if words:
            sql += "WHERE instr(json_extract(meta,'$.node.title')||json_extract(meta,'$.node.summary'),?)>0 "
            args.append(words)
        sql += "ORDER BY modified DESC"
    with connection(path) as db:
        return [json.loads(row[0])["node"] for row in db.execute(sql+" LIMIT ?", (*args, limit))]
