"""Manage one isolated ThoughtFlow 0.2 installation per Linux user."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import socket
import subprocess
import sys

PROJECT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(PROJECT))

from scripts import releases as rel
from scripts import retention
from scripts.service import LEGACY_SERVICE, SERVICE, Service, atomic, config_root, require, systemctl, unit_config

INSTANCE = "instance.json"


def config_home(override=None):
    """Prefer the managed service, even when stopped. Never move an existing instance."""
    root = config_root()
    known = {path for name in (SERVICE, LEGACY_SERVICE) if (path := unit_config(name))}
    if not known:
        known = {p for p in (root / "thoughtflow", root / "thoughtflow-02") if (p / INSTANCE).is_file()}
    if override is not None:
        path = directory(override)
        require(not known or path in known, "与现有服务的配置目录不符，未修改")
        return path
    require(len(known) <= 1, "存在多个配置目录，请用 --config-dir 指定")
    return directory(next(iter(known), root / "thoughtflow"))


@contextmanager
def operation(config):
    import fcntl
    config.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (config / "operation.lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("已有安装、备份、升级或清理操作正在执行") from exc
        yield


def directory(value):
    path = Path(value).expanduser().absolute()
    require(not path.is_symlink(), f"目录不能为符号链接 · {path}")
    path = path.resolve()
    require(path != Path("/") and not any(ord(c) < 32 or c == "\\" for c in str(path))
            and str(path) == str(path).strip(), "无效目录")
    return path


def settings(args, source):
    home = Path.home()
    return dict(source=str(source),
                app=str(directory(args.install_dir or home / ".local/share/thoughtflow")),
                data=str(directory(args.data_dir or home / "data/thoughtflow")),
                backups=str(directory(args.backup_dir or home / "backup/thoughtflow")),
                port=args.port if args.port is not None else 17839, daily=None)


def free_port(port):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as exc:
            raise RuntimeError(f"本机端口不可用 · {port}") from exc


class Installation:
    def __init__(self, config, info):
        self.config = config
        self.info = info
        self.app = directory(info["app"])
        self.data = directory(info["data"])
        self.backups = directory(info["backups"])
        self.source = Path(info["source"])
        roots = (self.app, self.data, self.backups, self.source, config.resolve())
        for path in (*roots[:3], config):
            require(not any((p / rel.MARKER).exists() or (p / "vault/vault.json").exists()
                            for p in path.parents), f"请勿在其他工作区内安装 · {path}")
        for i, path in enumerate(roots):
            for other in roots[i + 1:]:
                require(not (path.is_relative_to(other) or other.is_relative_to(path)),
                        f"程序、源码、数据、配置和备份目录须相互独立 · {path} · {other}")
        require(1 <= info["port"] <= 65535, "服务端口应为 1 至 65535")
        self.releases = self.app / "releases"
        self.journal = self.app / ".switch.json"
        name = LEGACY_SERVICE if unit_config(LEGACY_SERVICE) == config else SERVICE
        self.service = Service(config, self.app, self.data, info["port"], name)

    def save(self):
        rel.save(self.config / INSTANCE, self.info)

    def current(self):
        release = rel.linked(self.app, "current")
        require(release, "找不到当前版本")
        return release

    def verify_data(self):
        rel.validate_data(self.data, self.info["vault"])

    def prepare(self, local, commit):
        sha = rel.source_commit(self.source, local=local, commit=commit)
        print(f"准备独立版本 · {sha}", flush=True)
        return rel.build(self.source, self.releases, sha)

    def snapshot(self, release, purpose):
        self.verify_data()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        dest = self.backups / f"{stamp}-{purpose}-{release.name[:12]}"
        rel.copy(release, self.data, dest)
        rel.validate_data(dest, self.info["vault"])
        rel.save(dest / retention.STAMP, retention.receipt(dest, purpose, release.name, self.info["vault"]))
        print(f"备份已校验 · {dest}", flush=True)
        return dest

    def install(self):
        name = self.service.name
        unit = self.service.units / name
        require(self.service.inspect(allow_missing=True) is None and not unit.exists(),
                f"已有同名服务 · {name}")
        free_port(self.service.port)
        app_id = self.app / ".managed.json"
        if self.app.exists() and any(self.app.iterdir()):
            require(app_id.is_file() and rel.read(app_id) == self.info, "安装目录非空或属于其他实例")
        if self.data.exists() and any(self.data.iterdir()):
            rel.validate_data(self.data)
            require(rel.read(self.data / rel.MARKER)["schema"] == rel.SCHEMA,
                    "安装服务前请用 scripts/migrate_workspace.py 备份并迁移旧工作区")
        self.app.mkdir(parents=True, exist_ok=True)
        rel.save(app_id, self.info)
        self.backups.mkdir(parents=True, exist_ok=True)
        require(not (self.backups / rel.MARKER).exists() and not (self.backups / "vault/vault.json").exists(),
                "备份目录不能是工作区")
        release = self.prepare(True, None)
        if not self.data.exists() or not any(self.data.iterdir()):
            rel.run(rel.python(release), "-m", "thoughtflow", "--root", self.data, "workspace", "init",
                    cwd=release)
        self.info["vault"] = rel.validate_data(self.data)
        backup = self.snapshot(release, "install")
        rel.probe(release, backup, self.info["vault"])
        rel.point(self.app, "current", release)
        try:
            atomic(unit, self.service.service_text())
            systemctl("daemon-reload")
            self.service.start(release)
            systemctl("enable", name)
            self.save()
        except (Exception, KeyboardInterrupt):
            if unit.is_file() and unit.read_text(encoding="utf8") == self.service.service_text():
                systemctl("stop", name)
                systemctl("disable", name)
                unit.unlink()
                systemctl("daemon-reload")
            raise
        self.status()

    def status(self):
        current = self.current()
        previous = rel.linked(self.app, "previous")
        props = self.service.inspect()
        running = props["ActiveState"] == "active"
        healthy = running and self.service.healthy(current)
        stamp = rel.read(current / rel.STAMP)
        print(f"服务 {self.service.name} · {props['ActiveState']} · PID {props.get('MainPID', '0')}")
        print(f"当前 {stamp['version']} · {current.name}")
        print(f"上一版 {previous.name if previous else '无'}")
        print(f"本机 http://127.0.0.1:{self.service.port}/ · 健康检查 "
              + ("通过" if healthy else "失败" if running else "未运行"))
        print(f"程序目录 {self.app}\n配置目录 {self.config}\n工作区 {self.data}\n备份目录 {self.backups}")
        print("每日备份 " + ((self.info["daily"] + " 北京时间") if self.info["daily"] else "未启用"))
        print("自动清理 " + retention.summary(self.info))
        require(not self.journal.exists(), "维护操作中断，请运行 ./rollback.sh 恢复")
        require(props["ActiveState"] == "inactive" or healthy, "服务尚未就绪")

    def timer(self, at):
        before = self.info["daily"]
        if before == at:
            print("备份时间配置未变")
            return
        self.service.configure_timer(before, at)
        self.info["daily"] = at
        try:
            self.save()
        except (Exception, KeyboardInterrupt):
            self.info["daily"] = before
            self.service.configure_timer(at, before)
            raise
        print(f"每日备份已设为北京时间 {at}" if at else "每日备份已停止")

    def begin(self, current, active):
        previous = rel.linked(self.app, "previous")
        record = dict(current=current.name, previous=previous.name if previous else None, active=active,
                      marker=rel.read(self.data / rel.MARKER))
        rel.save(self.journal, record)

    def recover(self):
        job = rel.read(self.journal)
        old = rel.checked(self.releases, job["current"])
        prev = rel.checked(self.releases, job["previous"]) if job["previous"] else None
        self.service.stop()
        if job.get("marker", {}).get("schema") == rel.LEGACY:
            self.verify_data()
            rel.save(self.data / rel.MARKER, job["marker"])
        rel.point(self.app, "current", old)
        rel.point(self.app, "previous", prev)
        if job["active"]:
            self.service.start(old)
        self.journal.unlink()
        print(f"已恢复维护前的程序与启停状态 · {old.name}", flush=True)

    def maintain(self, purpose, target=None, *, no_backup=False):
        """Back up by default. Only an explicit, same-schema upgrade may opt out."""
        current = self.current()
        self.verify_data()
        legacy = rel.read(self.data / rel.MARKER)["schema"] == rel.LEGACY
        # Releases prepared by an older manager may still bear the old schema stamp.
        modern = target and ((target / "scripts/migrate_workspace.py").is_file()
                             or rel.read(target / rel.STAMP)["schema"] == rel.SCHEMA)
        if no_backup:
            require(purpose == "upgrade" and target and not legacy
                    and rel.read(current / rel.STAMP)["schema"] == rel.SCHEMA
                    and rel.read(target / rel.STAMP)["schema"] == rel.SCHEMA,
                    "仅限同存储格式的 0.2 升级跳过备份，迁移或回滚必须备份")
        if target == current and not (legacy and modern):
            print(f"已经是目标版本 · {current.name}")
            return
        require(not target or legacy or modern, "不能用旧存储程序打开新库，请先在独立目录恢复迁移前备份")
        active = self.service.running()
        self.begin(current, active)
        try:
            if active:
                self.service.stop()
            if not no_backup:
                backup = self.snapshot(current, purpose)
                if target:
                    rel.probe(target, backup, self.info["vault"])
            if target:
                if legacy and modern:
                    # This recovery copy is independent of normal automatic retention.
                    permanent = self.backups / ("migration-" + backup.name)
                    rel.run(rel.python(target), "scripts/migrate_workspace.py", self.data, permanent, cwd=target)
                rel.point(self.app, "current", target)
                if current != target:
                    rel.point(self.app, "previous", current)
            if active:
                self.service.start(target or current)
            self.journal.unlink()
        except (Exception, KeyboardInterrupt):
            print("维护失败，尝试恢复原程序和运行状态", file=sys.stderr)
            self.recover()
            raise
        if target:
            print(f"版本已切换 · {target.name}" + ("" if active else " · 保持停止，启动时检查健康状态"))
        if no_backup:
            print("本次升级按要求跳过数据备份和自动清理，现有备份计划不变")
            return
        # Keep cleanup outside the activation transaction. A pruning failure must
        # never undo a successful switch or mark a verified backup as failed.
        try:
            retention.cleanup(self, apply=True, automatic=True)
        except Exception as exc:
            print(f"维护已成功，自动清理未完成 · {exc}", file=sys.stderr)

    def dispatch(self, args):
        cmd = args.command
        if cmd == "status":
            self.status()
            return
        if cmd == "stop":
            self.service.stop()
            print("服务已停止")
            return
        if self.journal.exists():
            require(cmd == "rollback", "维护操作中断，请先运行 ./rollback.sh 恢复")
            self.recover()
            return
        if cmd == "cleanup":
            retention.cleanup(self, apply=args.apply)
            return
        if cmd == "backup" and (args.daily or args.disable_daily):
            self.timer(args.daily)
            return
        if cmd == "backup" and args.scheduled:
            require(self.info["daily"], "每日备份未启用")
        self.verify_data()
        if cmd == "start":
            self.service.start(self.current())
            self.status()
        elif cmd == "backup":
            self.maintain("daily" if args.scheduled else "manual")
        elif cmd == "upgrade":
            self.maintain("upgrade", self.prepare(args.local, args.commit), no_backup=args.no_backup)
        elif cmd == "rollback":
            target = rel.linked(self.app, "previous")
            require(target, "尚无可回滚版本")
            self.maintain("rollback", target)


def parser():
    p = argparse.ArgumentParser(description="ThoughtFlow 0.2 · Linux 用户服务")
    commands = p.add_subparsers(dest="command", required=True)
    install = commands.add_parser("install", help="从本仓库已提交的 HEAD 安装并启动")
    for option in ("install-dir", "data-dir", "backup-dir"):
        install.add_argument("--" + option, type=Path)
    install.add_argument("--port", type=int)
    commands.add_parser("start").add_argument("--auto", action="store_true", help=argparse.SUPPRESS)
    for verb in ("stop", "status", "rollback"):
        commands.add_parser(verb)
    upgrade = commands.add_parser("upgrade")
    upgrade.add_argument("--no-backup", action="store_true",
                         help="仅同存储格式，本次跳过升级前数据副本及其恢复预检，不清理旧版本和备份")
    group = upgrade.add_mutually_exclusive_group()
    group.add_argument("--local", action="store_true", help="使用当前仓库已提交的 HEAD")
    group.add_argument("--commit", help="使用本仓库已有的完整提交号")
    backup = commands.add_parser("backup").add_mutually_exclusive_group()
    backup.add_argument("--daily", metavar="HH:MM", help="开启每日离线备份，北京时间")
    backup.add_argument("--disable-daily", action="store_true", help="停用定时器")
    backup.add_argument("--scheduled", action="store_true", help=argparse.SUPPRESS)
    group = commands.add_parser("cleanup", description="预览本地清理计划，默认不删除").add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="只预览保留与删除清单（默认）")
    group.add_argument("--apply", action="store_true", help="根据当前保留规则执行清理")
    for sub in commands.choices.values():
        sub.add_argument("--config-dir", type=Path, help="配置目录，已安装时自动识别")
    return p


def main():
    args = parser().parse_args()
    config = config_home(args.config_dir)
    path = config / INSTANCE
    if args.command == "start" and args.auto and not path.exists():
        require(not any(unit_config(name) for name in (SERVICE, LEGACY_SERVICE)),
                "已存在用户服务，但找不到 instance.json，请检查配置目录")
        os.execv(sys.executable, [sys.executable, str(PROJECT / "scripts/start.py")])
    require(sys.platform == "linux" and sys.version_info >= (3, 12), "用户服务需要 Linux 和 Python 3.12+")
    os.umask(0o077)
    fresh = None
    if args.command != "install":
        require(path.is_file(), "尚未安装 0.2 用户服务，请先运行 ./install.sh")
    elif not path.exists():
        # Do not create a lock file inside another workspace or an old deployment.
        fresh = Installation(config, settings(args, PROJECT))
        require(not (config / rel.MARKER).exists() and not (config / "vault/vault.json").exists(),
                "配置目录不能是工作区")
        require(not (config / "deploy.conf").exists(), "发现旧版部署配置，请先核实并选择独立目录")
    with operation(config):
        if fresh and not path.exists():
            fresh.install()
            return
        installation = Installation(config, rel.read(path))
        if args.command == "install":
            wanted = settings(args, PROJECT)
            require(wanted["source"] == installation.info["source"], "此用户已从其他源码目录安装")
            for key, opt in (("app", "install_dir"), ("data", "data_dir"), ("backups", "backup_dir"),
                             ("port", "port")):
                if getattr(args, opt) is not None:
                    require(wanted[key] == installation.info[key], "已有不同的安装配置，未修改")
            installation.status()
            return
        installation.dispatch(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        sys.exit(f"ThoughtFlow · {exc}")
    except KeyboardInterrupt:
        sys.exit("操作已中止")
