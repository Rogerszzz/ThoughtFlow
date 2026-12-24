"""Retention of local service releases and complete backup directories only."""
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import re
import shutil
import stat
import sys

from scripts import releases as rel
from scripts.service import require

BEIJING = timezone(timedelta(hours=8))
RELEASES, BEFORE_SWITCH = 3, 3
DEFAULTS = dict(days=7, weeks=4, months=6)
LIMITS = dict(days=365, weeks=52, months=120)
STAMP = ".thoughtflow-backup.json"
BACKUP = re.compile(r"([0-9]{8}T[0-9]{6}\.[0-9]{6}Z)-(install|manual|upgrade|rollback|daily)-([0-9a-f]{12})")
INVALID = (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError)


def windows(info):
    """Never silently substitute shorter windows for a malformed configuration."""
    values = info.get("retention", DEFAULTS)
    require(isinstance(values, dict) and values.keys() == LIMITS.keys() and
            all(type(values[k]) is int and 1 <= values[k] <= limit for k, limit in LIMITS.items()),
            "备份保留期限须为整数，天 1–365、周 1–52、月 1–120")
    return values.copy()


def summary(info):
    w = windows(info)
    return (f"程序 {RELEASES} 版 · 升级前、回滚前各 {BEFORE_SWITCH} 份 · "
            f"近 {w['days']} 天 / {w['weeks']} 周 / {w['months']} 月 · 手动和安装备份长期保留")


@dataclass(frozen=True)
class Entry:
    path: Path
    kind: str
    when: datetime
    identity: tuple


def receipt(dest, purpose, commit, vault):
    return dict(schema="thoughtflow/backup-1", name=dest.name, purpose=purpose,
                commit=rel.revision(commit), vault=vault)


def identity(path, directory=False):
    info = path.lstat()
    valid = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    require(valid and info.st_uid == os.getuid(), f"目录或文件归属异常 · {path}")
    return info.st_dev, info.st_ino, info.st_ctime_ns


def inspect_release(path):
    root = identity(path, True)
    marker = path / rel.STAMP
    tag = identity(marker)
    rel.checked(path.parent, path.name)
    require(rel.read(marker)["version"].startswith("0.2."), "版本不匹配")
    require(not (path / rel.MARKER).exists() and not (path / "vault").exists()
            and not (path / "knowledge").exists(), "程序目录内有工作区文件")
    built = datetime.fromtimestamp(marker.stat().st_mtime, timezone.utc)
    return Entry(path, "release", built, (root, tag))


def inspect_backup(path, vault):
    match = BACKUP.fullmatch(path.name)
    require(match, "非托管备份名")
    stamp, kind, prefix = match.groups()
    when = datetime.strptime(stamp, "%Y%m%dT%H%M%S.%fZ").replace(tzinfo=timezone.utc)
    root = identity(path, True)
    legacy = rel.read(path / rel.MARKER)["schema"] == rel.LEGACY
    if legacy:
        identity(path / "vault/commits", True)
    for folder in ("knowledge", "vault", "runtime"):
        identity(path / folder, True)
    ids = [root, identity(path / rel.MARKER), identity(path / "vault/vault.json")]
    rel.validate_data(path, vault)
    require(rel.read(path / "vault/vault.json")["schema"] == "thoughtflow/1", "历史格式不符")
    names = {p.name for p in path.iterdir()}
    require(names <= {rel.MARKER, "knowledge", "vault", "runtime", STAMP}, "含额外文件")
    # A backup opened as an active workspace must not be aged out.
    runtime = path / "runtime"
    allowed = {"control.sqlite", "index.sqlite", "reviews.sqlite", "mentor.json", "workspace-recent.json",
               "scheduler.lock", "paths.json", "workspace-id", "graph-settings.json"}
    for file in runtime.iterdir():
        require(file.name in allowed, "运行目录已改变")
        identity(file)
    if not legacy:
        require((runtime / "workspace-id").read_text() == vault, "备份身份不匹配")
        require({p.name for p in (path / "vault").iterdir()} == {"vault.json"}, "含意外历史数据")
    for name in (("control.sqlite", "index.sqlite") if legacy else ()):
        with (runtime / name).open("rb") as db:
            require(db.read(16) == b"SQLite format 3\x00", "备份索引缺失或不完整")
    # Earlier 0.2 snapshots used only the generated name, vault ID and directory layout.
    if STAMP in names:
        marker = path / STAMP
        ids.append(identity(marker))
        saved = rel.read(marker)
        require(saved == receipt(path, kind, saved["commit"], vault)
                and saved["commit"].startswith(prefix), "备份标记不匹配")
    return Entry(path, kind, when, tuple(ids))


def period_keys(when, now, policy):
    """Calendar windows include the current day, Monday-based week and month."""
    day = when.astimezone(BEIJING).date()
    today = now.astimezone(BEIJING).date()
    week = day - timedelta(days=day.weekday())
    monday = today - timedelta(days=today.weekday())
    if 0 <= (today - day).days < policy["days"]:
        yield "日", day
    if 0 <= (monday - week).days < policy["weeks"] * 7:
        yield "周", week
    if 0 <= (today.year - day.year) * 12 + today.month - day.month < policy["months"]:
        yield "月", (day.year, day.month)


def keep_reasons(entries, now, current, previous, policy=DEFAULTS):
    """Select one newest daily snapshot per bucket, with no extra copies on disk."""
    keep = {}
    seen = set()
    first_daily = True
    counts = {"upgrade": 0, "rollback": 0}
    protected = {current: "当前版本"}
    if previous:
        protected[previous] = "回滚版本"
    slots = max(0, RELEASES - len(protected))
    for item in sorted(entries, key=lambda e: (e.when, e.path.name), reverse=True):
        path, kind = item.path, item.kind
        if path in protected:
            keep[path] = protected[path]
        elif item.when > now:
            keep[path] = "时间晚于当前时间"
        elif kind == "release":
            if slots:
                keep[path] = "近期构建"
                slots -= 1
        elif kind in counts:
            counts[kind] += 1
            if counts[kind] <= BEFORE_SWITCH:
                keep[path] = "近期升级前备份" if kind == "upgrade" else "近期回滚前备份"
        elif kind == "daily":
            keys = list(period_keys(item.when, now, policy))
            labels = [key[0] for key in keys if key not in seen]
            if labels:
                keep[path] = "/".join(labels) + "保留点"
            elif first_daily:
                # A paused timer may have only snapshots older than all three windows.
                keep[path] = "最后一份定时备份"
            seen.update(keys)
            first_daily = False
        else:
            keep[path] = "长期保留"
    return keep


def guard(inst):
    """Fail closed on changed installation paths, a pending switch or an unhealthy process."""
    require(not inst.journal.exists() and not inst.journal.is_symlink(), "仍有未完成的版本切换")
    inst.verify_data()
    marker = inst.app / ".managed.json"
    identity(marker)
    owner = rel.read(marker)
    for key, folder in (("app", inst.app), ("data", inst.data), ("backups", inst.backups)):
        require(str(folder) == inst.info[key] == owner[key] and folder.resolve(strict=True) == folder,
                "安装路径与原始配置不符")
    identity(inst.releases, True)
    identity(inst.backups, True)
    current, previous = inst.current(), rel.linked(inst.app, "previous")
    if inst.service.running():
        require(inst.service.healthy(current), "服务状态异常，跳过清理")
    return current, previous


def mounts():
    # Unlike st_dev alone, mountinfo also covers bind mounts on the same device.
    paths = set()
    with open("/proc/self/mountinfo", encoding="utf8", errors="surrogateescape") as source:
        for line in source:
            raw = line.split()[4]
            paths.add(Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), raw)))
    return paths


@contextmanager
def backup_lock(item, apply):
    """Respect the same writer lock used while restoring a copy. Preview creates no files."""
    import fcntl
    directory = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    root = os.open(item.path, directory)
    try:
        info = os.fstat(root)
        require((info.st_dev, info.st_ino, info.st_ctime_ns) == item.identity[0], "备份目录已被替换")
        runtime = os.open("runtime", directory, dir_fd=root)
    finally:
        os.close(root)
    flags = (os.O_RDWR | os.O_CREAT if apply else os.O_RDONLY) | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        try:
            fd = os.open("scheduler.lock", flags, 0o600, dir_fd=runtime)
        except FileNotFoundError:
            if apply:
                raise
            fd = None
    finally:
        os.close(runtime)
    try:
        if fd is not None:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        if fd is not None:
            os.close(fd)


def remove(inst, item, pins):
    path = item.path
    require(shutil.rmtree.avoids_symlink_attacks, "平台不支持安全目录删除")
    require(not inst.journal.exists() and not inst.journal.is_symlink(), "版本切换中")
    if item.kind == "release":
        require((inst.current(), rel.linked(inst.app, "previous")) == pins
                and path not in pins, "版本指向已改变")
        fresh = inspect_release(path)
    else:
        fresh = inspect_backup(path, inst.info["vault"])
    require(fresh == item, "清理过程中目录已发生变化")
    require(path.parent.resolve(strict=True) == path.parent, "父目录已改变")
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        info = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
        require((info.st_dev, info.st_ino, info.st_ctime_ns) == item.identity[0], "目标目录已被替换")
        shutil.rmtree(path.name, dir_fd=fd)
    finally:
        os.close(fd)


def cleanup(inst, *, apply=False, automatic=False, now=None):
    """Called with the installation's existing exclusive operation lock held."""
    pins = guard(inst)
    now = now or datetime.now(timezone.utc)
    entries, skipped = [], 0
    mounted = mounts()
    for root in (inst.releases, inst.backups):
        for path in sorted(root.iterdir()):
            try:
                require(not any(m.is_relative_to(path) for m in mounted), "包含挂载点")
                if root == inst.releases:
                    item = inspect_release(path)
                else:
                    item = inspect_backup(path, inst.info["vault"])
                entries.append(item)
            except INVALID as error:
                skipped += 1
                if not automatic:
                    print(f"跳过 {path.name!r} · {error}")
    require(set(pins) - {None} <= {e.path for e in entries}, "当前或回滚版本无法安全确认")
    keep = keep_reasons(entries, now, *pins, policy=windows(inst.info))
    if not automatic:
        print(summary(inst.info))
    count = failures = 0
    for item in entries:
        if item.path in keep:
            if not automatic:
                print(f"保留 {item.path.name} · {keep[item.path]}")
            continue
        try:
            lock = nullcontext() if item.kind == "release" else backup_lock(item, apply)
            with lock:
                if apply:
                    remove(inst, item, pins)
                print(f"{'已删除' if apply else '拟删除'} {item.path}")
                count += 1
        except BlockingIOError:
            skipped += 1
            print(f"占用中，跳过 {item.path.name}", file=sys.stderr)
        except INVALID as error:
            failures += 1
            print(f"清理未完成 · {item.path.name} · {error}", file=sys.stderr)
    print(f"{'清理' if apply else '预览'} · {'删除' if apply else '拟删除'} {count} · "
          f"保留 {len(keep)} · 跳过 {skipped} · 失败 {failures}")
    require(not failures, "部分项目清理失败，请查看日志")
    return count
