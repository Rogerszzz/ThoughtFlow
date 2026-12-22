"""Durable UTF-8 assets, append-only change sets, and a replaceable SQLite index."""
import contextlib
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
import uuid


class Error(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def check(ok, message, status=400):
    if not ok:
        raise Error(message, status)


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='milliseconds')


def uid(prefix):
    return prefix + '_' + uuid.uuid4().hex


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def atomic(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('.' + uuid.uuid4().hex + '.tmp')
    try:
        with tmp.open('xb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def source(cell):
    text = cell.get('source', '')
    return ''.join(text) if isinstance(text, list) else text


def body(a):
    if a.get('book'):
        return '\n\n'.join(source(cell) for cell in a['book']['cells'])
    return a.get('body', '')


def parts(a):
    if a.get('book'):
        return [('单元 ' + str(i + 1) + ' · ' + c['id'], source(c))
                for i, c in enumerate(a['book']['cells'])]
    if a['kind'] == 'source':
        return [(p['at'], p['text']) for p in a.get('parts', [])]
    return [('第 %d 行' % (i + 1), line)
            for i, line in enumerate(body(a).splitlines()) if line.strip()]


def cite(a, phrase=None):
    for at, text in parts(a):
        if phrase and phrase not in text:
            continue
        i = max(0, text.find(phrase) - 36) if phrase else 0
        quote = text[i:i + max(150, len(phrase or '') + 36)]
        if quote.strip():
            return {'id': a['id'], 'rev': a['rev'], 'locator': at, 'quote': quote}
    if phrase:
        raise Error('找不到对应版本中的逐字引文')
    return {'id': a['id'], 'rev': a['rev'], 'locator': '标题', 'quote': a['title']}


def verify_ref(a, ref):
    check(ref.get('rev') == a['rev'] and ref.get('id') == a['id'], '引用版本不一致', 409)
    items = [('标题', a['title'])] + parts(a)
    q = ref.get('quote')
    check(isinstance(q, str) and q.strip() and any(
        at == ref.get('locator') and q in text for at, text in items), '引文与原文不匹配', 422)


KINDS = {'note': 'nt', 'stage': 'st', 'source': 'so', 'edge': 'ed',
         'concept': 'co', 'context': 'cx', 'run': 'rn', 'card': 'ca', 'analysis': 'an',
         'review': 'rv', 'directive': 'di', 'goal': 'go', 'decision': 'de'}
SEARCHABLE = ('note', 'stage', 'source', 'card', 'concept', 'run', 'goal')
VALID_ID = re.compile(r'[a-z]{2}_[0-9a-f]{32}\Z')


def encode(a):
    d = a.copy()
    if d['kind'] == 'note':
        if d.get('book'):
            b = d.pop('book')
            return 'ipynb', dumps({**b, 'metadata': {**b.get('metadata', {}),
                                                    'thoughtflow_asset': d}}).encode()
        text = d.pop('body', '')
        return 'md', ('---\n' + dumps(d) + '\n---\n' + text).encode()
    return 'json', (json.dumps(d, ensure_ascii=False, indent=2, sort_keys=True,
                               allow_nan=False) + '\n').encode()


def decode(path, raw):
    if path.suffix == '.md':
        first, meta, sep, text = raw.decode().split('\n', 3)
        check(first == sep == '---', '笔记元数据缺失', 409)
        return {**json.loads(meta), 'body': text}
    obj = json.loads(raw)
    if path.suffix == '.ipynb':
        meta = obj['metadata'].pop('thoughtflow_asset')
        obj['metadata'] = obj.get('metadata', {})
        return {**meta, 'book': obj}
    return obj


def terms(text):
    tokens = []
    for token in re.findall(r'[\u3400-\u9fff]+|[a-zA-Z0-9_]+', text.lower()):
        if '\u3400' <= token[0] <= '\u9fff':
            tokens.extend(token)
            tokens.extend(token[i:i+2] for i in range(len(token)-1))
        else:
            tokens.append(token)
    return ' '.join(tokens)


INDEX = """
CREATE TABLE IF NOT EXISTS idx.revs(
 id TEXT, rev INTEGER, file TEXT UNIQUE, sha TEXT, PRIMARY KEY(id,rev));
CREATE TABLE IF NOT EXISTS idx.heads(
 id TEXT PRIMARY KEY, rev INTEGER, kind TEXT, title TEXT, updated TEXT, tags TEXT,
 state TEXT, parent TEXT, summary TEXT, extra TEXT);
CREATE INDEX IF NOT EXISTS idx.head_kind ON heads(kind,updated DESC);
CREATE INDEX IF NOT EXISTS idx.head_parent ON heads(parent,kind);
CREATE TABLE IF NOT EXISTS idx.applied(seq INTEGER PRIMARY KEY, sha TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS idx.fts USING fts5(id UNINDEXED,title,content);
"""
RUNTIME = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS jobs(
 id TEXT PRIMARY KEY,target TEXT,rev INTEGER,reason TEXT,due REAL,status TEXT,
 epoch INTEGER,tries INTEGER DEFAULT 0,detail TEXT DEFAULT '',updated TEXT);
CREATE INDEX IF NOT EXISTS job_due ON jobs(status,due);
CREATE TABLE IF NOT EXISTS clients(
 id TEXT PRIMARY KEY,name TEXT,secret TEXT,mode TEXT,readable INTEGER,enabled INTEGER);
CREATE TABLE IF NOT EXISTS remote_clients(
 client TEXT PRIMARY KEY,resource TEXT NOT NULL,pair_hash TEXT UNIQUE,pair_until INTEGER);
CREATE TABLE IF NOT EXISTS oauth_apps(
 id TEXT PRIMARY KEY,resource TEXT NOT NULL,metadata TEXT NOT NULL,issued INTEGER);
CREATE TABLE IF NOT EXISTS oauth_sessions(
 client TEXT PRIMARY KEY,app TEXT NOT NULL,access_hash TEXT UNIQUE,access_until INTEGER,
 refresh_hash TEXT UNIQUE,refresh_until INTEGER);
CREATE TABLE IF NOT EXISTS grants(client TEXT, target TEXT, rev INTEGER, PRIMARY KEY(client,target));
CREATE TABLE IF NOT EXISTS tickets(id TEXT PRIMARY KEY,client TEXT,expires REAL);
CREATE TABLE IF NOT EXISTS receipts(
 id TEXT PRIMARY KEY, client TEXT, stamp TEXT, hash TEXT, status TEXT, target TEXT, payload TEXT,
 UNIQUE(client,stamp));
CREATE TABLE IF NOT EXISTS paths(id TEXT PRIMARY KEY, file TEXT UNIQUE);
"""
DEFAULTS = dict(level=3, model='deepseek4.1-flash', auto_model=False, epoch=1,
                chat_archive=False, debounce=180)


def connect(root):
    db = sqlite3.connect(root / 'runtime' / 'control.sqlite', timeout=20, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('ATTACH DATABASE ? AS idx', (str(root / 'runtime' / 'index.sqlite'),))
    db.execute('PRAGMA synchronous=FULL')
    db.execute('PRAGMA idx.synchronous=FULL')
    return db


class Store:
    """Every process takes the same SQLite writer lock before publishing a set."""
    def __init__(self, root, create=True):
        self.root = Path(root).expanduser().resolve()
        project = Path(__file__).resolve().parents[1]
        check(self.root != project and project not in self.root.parents, '数据目录必须在程序目录以外')
        self.vault = self.root / 'vault'
        self.runtime = self.root / 'runtime'
        if not create:
            check((self.vault / 'vault.json').is_file(), '未发现指定知识库')
        self.runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
        (self.vault / 'commits').mkdir(parents=True, exist_ok=True)
        with contextlib.closing(connect(self.root)) as db:
            db.executescript(RUNTIME + INDEX)
            db.execute('BEGIN IMMEDIATE')
            marker = self.vault / 'vault.json'
            if not marker.is_file():
                check(not any((self.vault / 'commits').iterdir()), '原始库标识缺失，禁止自动初始化')
                atomic(self.vault/'.gitattributes',b'* -text\n')
                atomic(marker, dumps({'vault_id': uid('va'), 'schema': 'thoughtflow/1'}).encode())
            meta = json.loads(marker.read_bytes())
            check(meta['schema'] == 'thoughtflow/1', '资产格式不支持')
            self.id = meta['vault_id']
            db.execute("INSERT OR IGNORE INTO settings VALUES('vault',?)", (self.id,))
            check(db.execute("SELECT value FROM settings WHERE key='vault'").fetchone()[0] == self.id,
                  '库与运行目录不匹配，禁止继承其他库的访问授权', 409)
            db.commit()
        with self.tx():
            pass

    @contextlib.contextmanager
    def tx(self, rebuild=False):
        with contextlib.closing(connect(self.root)) as db:
            db.execute('BEGIN IMMEDIATE')
            try:
                s = Tx(self, db)
                if rebuild:
                    prev=db.execute('SELECT MAX(seq) FROM idx.applied').fetchone()[0] or 0
                    check(not prev or s.marker(prev).is_file(),'最近的提交记录缺失',409)
                    for tbl in ('revs', 'heads', 'fts', 'applied'):
                        db.execute('DELETE FROM idx.' + tbl)
                s.replay(rebuild)
                yield s
                s.publish()
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def verify(self):
        with self.tx(rebuild=True) as s:
            total = s.one('SELECT count(*) FROM idx.revs')[0]
            refs = 0
            for row in s.all('SELECT id,rev FROM idx.revs'):
                a = s.get(*row)
                for ref in a.get('refs', []):
                    verify_ref(s.get(ref['id'], ref['rev']), ref)
                    refs += 1
                if a['kind'] == 'edge':
                    for k in ('src', 'dst'):
                        check(s.get(a[k])['kind'] == 'concept', '关系端点无效')
            return {'objects': s.one('SELECT count(*) FROM idx.heads')[0],
                    'revisions': total, 'references': refs, 'vault': self.id}


class Tx:
    def __init__(self, store, db):
        self.store, self.db, self.changes = store, db, {}
        self.vault = store.vault

    def one(self, sql, args=()):
        return self.db.execute(sql, args).fetchone()

    def all(self, sql, args=()):
        return self.db.execute(sql, args).fetchall()

    def config(self):
        r = self.one("SELECT value FROM settings WHERE key='config'")
        return {**DEFAULTS, **(json.loads(r[0]) if r else {})}

    def current(self, oid):
        if oid in self.changes:
            return self.changes[oid]['rev']
        r = self.one('SELECT rev FROM idx.heads WHERE id=?', (oid,))
        return r[0] if r else 0

    def read(self, row):
        path = (self.vault / row['file']).resolve()
        check(self.vault in path.parents and path.is_file(), '缺少资产文件，请核对备份', 409)
        raw = path.read_bytes()
        check(digest(raw) == row['sha'], '检测到外部文件变动，已阻止覆盖。请恢复版本或另行导入。', 409)
        return decode(path, raw)

    def get(self, oid, rev=None):
        if oid in self.changes and (rev is None or rev == self.changes[oid]['rev']):
            return self.changes[oid]
        row = self.one('SELECT * FROM idx.revs WHERE id=? AND rev=?',
                       (oid, self.current(oid) if rev is None else rev))
        check(row, '内容不存在或不可访问', 404)
        return self.read(row)

    def list(self, kind, parent=None, limit=100):
        sql = 'SELECT id FROM idx.heads WHERE kind=?'
        args = [kind]
        if parent is not None:
            sql += ' AND parent=?'
            args.append(parent)
        return [self.get(r['id']) for r in self.all(
            sql+' ORDER BY updated DESC,rowid DESC LIMIT ?', (*args, limit))]

    def put(self, kind, title, *, oid=None, base=0, owner='human', **fields):
        oid = oid or uid(KINDS[kind])
        check(VALID_ID.fullmatch(oid) and oid.startswith(KINDS[kind]+'_'), '对象编号无效')
        check(oid not in self.changes and base == self.current(oid), '版本已经变化，请先查看新版', 409)
        if base:
            self.get(oid, base)
        check(isinstance(title, str) and 0 < len(title.strip()) <= 250, '标题需为 1 至 250 字')
        for ref in fields.get('refs', []):
            verify_ref(self.get(ref['id'], ref['rev']), ref)
        a = dict(fields, kind=kind, id=oid, rev=base+1, owner=owner,
                 title=title.strip(), updated_at=now())
        self.changes[oid] = a
        return a

    def revise(self, record, **diff):
        a = {**record, **diff}
        a.pop('updated_at')
        return self.put(oid=a.pop('id'), base=a.pop('rev'), **a)

    def index(self, a, file, sha):
        k, oid = a['kind'], a['id']
        check(a['rev'] == self.current(oid)+1, '资产版本不连续', 409)
        self.db.execute('INSERT INTO idx.revs VALUES(?,?,?,?)', (oid, a['rev'], file, sha))
        text = body(a)
        extra = {f: a[f] for f in ('question','format','state','src','dst','client','reason',
                                    'context_id','locator','via','method') if f in a}
        self.db.execute('INSERT OR REPLACE INTO idx.heads VALUES(?,?,?,?,?,?,?,?,?,?)',
                        (oid,a['rev'],k,a['title'],a['updated_at'],dumps(a.get('tags',[])),
                         a.get('state',''),a.get('parent',''),text[:220],dumps(extra)))
        if k in SEARCHABLE:
            if a['rev'] > 1:
                self.db.execute('DELETE FROM idx.fts WHERE id=?', (oid,))
            self.db.execute('INSERT INTO idx.fts VALUES(?,?,?)',
                            (oid,terms(a['title']+' '+' '.join(a.get('tags',[]))),
                             terms(a.get('question','')+' '+text)))

    def replay(self, full=False):
        last = self.one('SELECT seq,sha FROM idx.applied ORDER BY seq DESC LIMIT 1')
        self.seq,self.previous = tuple(last) if last else (0,'')
        if self.seq:
            check(self.marker(self.seq).is_file() and digest(self.marker(self.seq).read_bytes()) == self.previous,
                  '提交记录缺失或已变化', 409)
        while self.marker(self.seq+1).exists():
            raw = self.marker(self.seq+1).read_bytes()
            event = json.loads(raw)
            check(event['vault']==self.store.id and event['prev']==self.previous and event['seq']==self.seq+1,
                  '提交顺序或库标识不一致', 409)
            for item in event['items']:
                a = self.read(item)
                check(item['id']==a['id'] and item['rev']==a['rev'], '资产清单不匹配', 409)
                self.index(a,item['file'],item['sha'])
            self.seq += 1
            self.previous = digest(raw)
            self.db.execute('INSERT INTO idx.applied VALUES(?,?)', (self.seq,self.previous))
        if full:
            check(sum(1 for _ in (self.vault/'commits').glob('*.json'))==self.seq, '提交记录断号',409)

    def marker(self, n):
        return self.vault / 'commits' / ('%012d.json' % n)

    def publish(self):
        if not self.changes:
            return
        pending, self.changes = self.changes, {}
        items = []
        for oid,a in pending.items():
            ext, raw = encode(a)
            sha = digest(raw)
            folder = 'analyses' if a['kind']=='analysis' else a['kind']+'s'
            file = f"{folder}/{oid}/{a['rev']:06d}-{sha[:12]}.{ext}"
            p = self.vault / file
            check(self.vault in p.resolve().parents, '资产路径越界')
            if p.exists():
                check(digest(p.read_bytes()) == sha, '目标文件意外变化', 409)
            else:
                atomic(p,raw)
            self.index(a,file,sha)
            items.append(dict(id=oid,rev=a['rev'],file=file,sha=sha))
        seq = self.seq+1
        raw = dumps(dict(vault=self.store.id,seq=seq,prev=self.previous,items=items)).encode()
        self.db.execute('INSERT INTO idx.applied VALUES(?,?)',(seq,digest(raw)))
        atomic(self.marker(seq),raw)

