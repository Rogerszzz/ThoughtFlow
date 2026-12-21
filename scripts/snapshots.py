"""Offline, same-host ThoughtFlow snapshots. Only operate on private, local paths."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import uuid


def stamp():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + uuid.uuid4().hex[:8]


def metadata(root):
    marker = root / 'vault/vault.json'
    meta = json.loads(marker.read_bytes())
    if meta.get('schema') != 'thoughtflow/1' or not meta.get('vault_id'):
        raise ValueError(f'未识别的知识库格式，停止操作 · {marker}')
    return meta['vault_id']


@contextmanager
def offline(root):
    """Also exclude a foreground scheduler and in-flight CLI/MCP transactions."""
    for path in ('vault', 'runtime', 'vault/vault.json', 'runtime/control.sqlite',
                 'runtime/scheduler.lock'):
        if (root / path).is_symlink():
            raise ValueError(f'数据目录含符号链接 · {path}')
    with (root / 'runtime/scheduler.lock').open('a+b') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('请先停止占用这个库的工作台') from None
        uri = (root / 'runtime/control.sqlite').as_uri() + '?mode=rw'
        with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT value FROM settings WHERE key='vault'").fetchone() != (metadata(root),):
                raise ValueError('授权数据库和知识库标识不一致')
            yield


def checksum(stream):
    return hashlib.file_digest(stream, 'sha256').hexdigest()


def sidecar(archive):
    return archive.with_suffix(archive.suffix + '.sha256')


def save(root, backups):
    """Caller has stopped systemd. Publish a pair only after both writes succeed."""
    backups.mkdir(mode=0o700, parents=True, exist_ok=True)
    final = backups / f'thoughtflow-{stamp()}.tar.gz'

    def include(info):
        if info.name == 'runtime/scheduler.lock':
            return None
        if not (info.isdir() or info.isfile()):
            raise ValueError(f'仅备份普通文件与目录，请检查链接或特殊文件 · {info.name}')
        return info

    with tempfile.TemporaryDirectory(dir=backups) as tmp:
        archive = Path(tmp) / final.name
        with offline(root), tarfile.open(archive, 'w:gz', compresslevel=1) as tar:
            for name in ('vault', 'runtime'):
                tar.add(root / name, arcname=name, filter=include)
        with archive.open('rb') as stream:
            digest = checksum(stream)
        sidecar(archive).write_text(f'{digest}  {final.name}\n', encoding='utf-8')
        sidecar(archive).replace(sidecar(final))
        archive.replace(final)
    print('已备份', final, flush=True)
    return final


def unpack(archive, target):
    """Extract only plain files under vault/ and runtime/ in a fresh private directory."""
    if any(target.iterdir()):
        raise ValueError('解包目录必须为空')
    expected = sidecar(archive).read_text(encoding='utf-8').split()
    with archive.open('rb') as stream:
        if not expected or expected[0] != checksum(stream):
            raise ValueError('备份 SHA-256 不匹配，请检查归档和校验文件')
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode='r|gz') as tar:
            for item in tar:
                path = Path(item.name)
                if (not path.parts or path.parts[0] not in ('vault', 'runtime')
                        or '..' in path.parts or not (item.isfile() or item.isdir())):
                    raise ValueError(f'备份包含不允许的路径或类型 · {item.name}')
                dest = target / path
                if item.isdir():
                    dest.mkdir(parents=True, exist_ok=True, mode=0o700)
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    with tar.extractfile(item) as src, dest.open('xb') as out:
                        shutil.copyfileobj(src, out, 256 * 1024)
                    if item.mode & 0o100:
                        dest.chmod(0o700)


def validate(release, root):
    """Run the candidate's full replay on a copy, never on the serving database."""
    vault_id = metadata(root)
    uri = (root / 'runtime/control.sqlite').as_uri() + '?mode=rw'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if db.execute('PRAGMA quick_check').fetchone() != ('ok',):
            raise ValueError('控制数据库完整性校验失败')
        if db.execute("SELECT value FROM settings WHERE key='vault'").fetchone() != (vault_id,):
            raise ValueError('控制数据库不属于备份的知识库')
    result = subprocess.check_output(
        [release / '.venv/bin/python', '-EsB', '-m', 'thoughtflow', '--root', root, 'check'],
        cwd=release, text=True, encoding='utf-8')
    stats = json.loads(result)
    if stats['vault'] != vault_id or metadata(root) != vault_id:
        raise ValueError('校验后的库号发生变化')
    print(f"副本校验通过 · {vault_id} · {stats['objects']} 个对象 · "
          f"{stats['revisions']} 个版本 · {stats['references']} 条引用", flush=True)
    return vault_id


@contextmanager
def verified_copy(release, archive, parent):
    # A sibling of the final destination allows renaming without a cross-device copy.
    with tempfile.TemporaryDirectory(dir=parent, prefix='.tf-restore-') as tmp:
        stage = Path(tmp) / 'data'
        stage.mkdir(mode=0o700)
        unpack(archive, stage)
        validate(release, stage)
        yield stage
