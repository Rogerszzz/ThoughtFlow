"""Workspace identity, checksums and atomic file operations."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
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


VALID_ID = re.compile(r'[a-z]{2}_[0-9a-f]{32}\Z')


def terms(text):
    tokens = []
    for token in re.findall(r'[\u3400-\u9fff]+|[a-zA-Z0-9_]+', text.lower()):
        if '\u3400' <= token[0] <= '\u9fff':
            tokens.extend(token)
            tokens.extend(token[i:i+2] for i in range(len(token)-1))
        else:
            tokens.append(token)
    return ' '.join(tokens)


class Store:
    """Bind the runtime and data directory without a history log."""
    def __init__(self, root, create=True):
        self.root = Path(root).expanduser().resolve()
        project = Path(__file__).resolve().parents[1]
        check(self.root != project and project not in self.root.parents, '数据目录必须在程序目录以外')
        self.vault = self.root / 'vault'
        self.runtime = self.root / 'runtime'
        if not create:
            check((self.vault / 'vault.json').is_file(), '未发现指定知识库')
        self.runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
        marker = self.vault / 'vault.json'
        if create:
            check(not marker.exists(), "库已存在")
            atomic(marker, dumps(dict(vault_id=uid("va"), schema="thoughtflow/1")).encode())
        self.id = json.loads(marker.read_bytes())["vault_id"]
        binding = self.runtime / "workspace-id"
        if not binding.exists():
            atomic(binding, self.id.encode())
        check(binding.read_bytes() == self.id.encode(), "运行目录与数据不匹配", 409)
