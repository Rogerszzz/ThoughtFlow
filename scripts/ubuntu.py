"""Release management for a single user's ThoughtFlow systemd service."""
import argparse
import contextlib
import fcntl
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time

import snapshots

PROJECT = Path(__file__).resolve().parents[1]
SERVICE = 'thoughtflow.service'
PORT = 17838
RELEASE = re.compile(r'v\d+\.\d+\.\d+(?:-[0-9a-f]{12})?(?:-extras)?')
MARKER = '.thoughtflow-release.json'


def write_file(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        new = Path(tmp) / path.name
        new.write_bytes(raw)
        new.replace(path)


def point(link, target):
    if link.exists() and not link.is_symlink():
        raise ValueError(f'拒绝覆盖普通目录或文件 · {link}')
    if target is None:
        link.unlink(missing_ok=True)
        return
    with tempfile.TemporaryDirectory(dir=link.parent) as tmp:
        new = Path(tmp) / 'link'
        new.symlink_to(target, target_is_directory=True)
        new.replace(link)


def git(*args):
    return subprocess.check_output(['git', '-C', PROJECT, *args], text=True).strip()


def release_info(path):
    if (not RELEASE.fullmatch(path.name) or path.is_symlink() or
            not (path / MARKER).is_file() or (path / MARKER).is_symlink()):
        raise ValueError(f'不是受管理的版本目录 · {path}')
    info = json.loads((path / MARKER).read_bytes())
    if (info.get('name') != path.name or not re.fullmatch('[0-9a-f]{40,64}', info.get('commit', ''))
            or info.get('schema') != 'thoughtflow/1'):
        raise ValueError(f'版本清单不匹配 · {path}')
    return info


def preflight(release):
    print('隔离自检', release.name, flush=True)
    subprocess.run([release / '.venv/bin/python', '-EsB', 'scripts/check_ubuntu.py'],
                   cwd=release, check=True)


def prepare(releases, ref, optional):
    """Resolve once. A checkout change during preparation cannot mix two commits."""
    if git('rev-parse', '--show-toplevel') != str(PROJECT):
        raise ValueError('请从 ThoughtFlow Git 仓库运行安装或部署命令')
    sha = git('rev-parse', '--verify', '--end-of-options', ref + '^{commit}')
    source = git('show', sha + ':thoughtflow/__init__.py')
    match = re.search(r"^VERSION = '(\d+\.\d+\.\d+)'$", source, re.M)
    if not match:
        raise ValueError('目标提交缺少可识别的版本号')
    tag = 'v' + match[1]
    tagged = tag in git('tag', '--points-at', sha).splitlines()
    name = tag if tagged else f'{tag}-{sha[:12]}'
    if optional:
        name += '-extras'
    path = releases / name
    print(f'准备 {name} · {sha}', flush=True)
    if path.exists() or path.is_symlink():
        if release_info(path)['commit'] != sha:
            raise ValueError('版本已指向另一提交，拒绝覆盖')
        preflight(path)
        return path

    # venv launchers remember absolute paths. Build in the final directory before linking.
    path.mkdir(mode=0o700)
    try:
        with tempfile.TemporaryDirectory(dir=releases) as tmp:
            archive = Path(tmp) / 'source.tar'
            git('archive', '--format=tar', '--output=' + str(archive), sha)
            with tarfile.open(archive) as tar:
                tar.extractall(path, filter='data')
        env = [sys.executable, '-Es', '-m', 'venv']
        if not optional:
            env.append('--without-pip')
        subprocess.run([*env, path / '.venv'], check=True)
        python = path / '.venv/bin/python'
        if optional:
            subprocess.run([python, '-Es', '-m', 'pip', 'install', '-r',
                            'requirements-optional.txt'], cwd=path, check=True)
            subprocess.run([python, '-Es', '-c', 'import mcp, pypdf'], cwd=path, check=True)
        preflight(path)
        info = dict(name=name, commit=sha, optional=optional, schema='thoughtflow/1')
        write_file(path / MARKER, json.dumps(info, indent=2).encode() + b'\n')
    except BaseException:
        shutil.rmtree(path)
        raise
    return path


def systemctl(*args):
    try:
        return subprocess.check_output(['systemctl', '--user', *args], text=True).strip()
    except subprocess.CalledProcessError as error:
        # Some managers return 4 for a unit that has never been installed.
        if (args[0] == 'show' and error.returncode == 4
                and 'LoadState=not-found' in error.stdout.splitlines()):
            return error.stdout.strip()
        raise


def healthy():
    try:
        with contextlib.closing(http.client.HTTPConnection('127.0.0.1', PORT, timeout=2)) as client:
            client.request('GET', '/health')
            response = client.getresponse()
            return response.status == 200 and json.loads(response.read(1024)) == {'service': 'ThoughtFlow'}
    except (OSError, http.client.HTTPException, ValueError):
        return False


def start():
    # Do not count an unrelated process already listening on this port as success.
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(('127.0.0.1', PORT))
    # An intentional restart should still work after a short burst of failed starts.
    try:
        systemctl('reset-failed', SERVICE)
    except subprocess.CalledProcessError:
        if systemctl('show', SERVICE, '-p', 'ActiveState', '--value') != 'inactive':
            raise
    systemctl('start', SERVICE)
    until = time.monotonic() + 60
    while time.monotonic() < until:
        if healthy() and systemctl('is-active', SERVICE) == 'active':
            print('工作台已就绪。新入口见 $XDG_RUNTIME_DIR/thoughtflow-entry', flush=True)
            return
        if systemctl('show', SERVICE, '-p', 'ActiveState', '--value') == 'failed':
            break
        time.sleep(0.25)
    raise RuntimeError('服务未通过健康检查，请查看 journalctl --user -u thoughtflow.service')


class Installation:
    def __init__(self, home):
        self.home = home
        self.app = home / 'apps/thoughtflow'
        self.releases = self.app / 'releases'
        self.current = self.app / 'current'
        self.previous = self.app / 'previous'
        self.data = self.app / 'data'
        self.backups = home / 'backups/thoughtflow'
        self.unit = home / '.config/systemd/user' / SERVICE
        self.template = (PROJECT / 'deploy/ubuntu' / SERVICE).read_bytes()
        self.legacy = (PROJECT / 'deploy/ubuntu/thoughtflow-0.1.1.service').read_bytes()

    def linked(self, link):
        if not link.is_symlink():
            if link.exists():
                raise ValueError(f'预期为版本链接 · {link}')
            return None
        target = link.resolve(strict=True)
        if target.parent != self.releases:
            raise ValueError(f'版本链接指向未知目录 · {link}')
        release_info(target)
        return target

    def data_root(self, first=False):
        old = self.home / 'ThoughtFlowData'
        new = self.home / 'data/thoughtflow'
        if self.data.is_symlink():
            path = self.data.resolve(strict=True)
            if path not in (old, new):
                raise ValueError('数据链接指向非托管路径，请核实配置')
        elif first and not self.data.exists():
            used = [p for p in (old, new) if p.is_symlink() or (p.exists() and any(p.iterdir()))]
            if len(used) > 1:
                raise ValueError('发现两处非空数据目录，请先确认保留哪一库')
            path = used[0] if used else new
        else:
            raise ValueError('数据链接缺失或已被更换，停止操作')
        if path.resolve() != path:
            raise ValueError('数据路径含符号链接，请先核实实际位置')
        if not first or (path.exists() and any(path.iterdir())):
            snapshots.metadata(path)
        return path

    def check_service(self, first=False):
        if self.unit.is_symlink():
            raise ValueError('用户服务是自定义链接，请先核实')
        content = self.unit.read_bytes() if self.unit.exists() else None
        if content != self.template and not (first and content in (None, self.legacy)):
            raise ValueError('服务配置缺失或已自定义，拒绝自动改写')
        props = systemctl('show', SERVICE, '-p', 'LoadState,ActiveState,FragmentPath,DropInPaths')
        fields = dict(line.split('=', 1) for line in props.splitlines())
        if fields.get('LoadState') not in ('loaded', 'not-found'):
            raise ValueError('服务未能加载，请先检查 systemctl --user status thoughtflow.service')
        if fields.get('DropInPaths') or fields.get('FragmentPath', '') not in ('', str(self.unit)):
            raise ValueError('发现其他服务模板或覆盖配置，请先核实')
        if (content is None) != (fields['LoadState'] == 'not-found'):
            raise ValueError('用户服务状态与磁盘不一致，请执行 systemctl --user daemon-reload 后重试')
        if fields.get('ActiveState') not in ('active', 'inactive', 'failed'):
            raise ValueError('当前用户服务状态不稳定，请稍后重试')
        return fields['ActiveState'] == 'active', content

    def managed(self):
        for path in self.releases.iterdir():
            try:
                release_info(path)
            except (OSError, ValueError, TypeError):
                continue
            yield path

    def prune(self):
        keep = {self.linked(self.current), self.linked(self.previous)} - {None}
        for path in sorted(self.managed(), key=lambda p: (p / MARKER).stat().st_mtime_ns, reverse=True):
            if len(keep) < 3:
                keep.add(path)
            elif path not in keep:
                print('清理旧程序', path.name)
                shutil.rmtree(path)

    def activate(self, candidate, first):
        old = self.linked(self.current)
        previous = self.linked(self.previous)
        root = self.data_root(first)
        active, original = self.check_service(first)
        if old == candidate and active and healthy():
            print('当前版本已在运行，未重启')
            return
        if original == self.legacy:
            if root != self.home / 'ThoughtFlowData':
                raise ValueError('检测到 0.1.1 服务但没有对应旧库，请先核对 ~/ThoughtFlowData')
            write_file(self.backups / ('legacy-' + snapshots.stamp() + '.service'), original)
        if active:
            systemctl('stop', SERVICE)
        had_link = self.data.is_symlink()
        switched = False
        try:
            if (root / 'vault/vault.json').is_file():
                archive = snapshots.save(root, self.backups)
                with snapshots.verified_copy(candidate, archive, root.parent):
                    pass
            elif first:
                root.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
                    fresh = Path(tmp) / 'data'
                    subprocess.run([candidate / '.venv/bin/python', '-EsB', '-c',
                                    'import sys; from thoughtflow.store import Store; Store(sys.argv[1])',
                                    fresh], cwd=candidate, check=True)
                    snapshots.metadata(fresh)
                    fresh.rename(root)
            else:
                raise ValueError('正式库标识缺失，已停止切换')
            if not had_link:
                point(self.data, root)
            point(self.current, candidate)
            switched = True
            if original != self.template:
                write_file(self.unit, self.template)
                systemctl('daemon-reload')
            start()
            if first:
                systemctl('enable', SERVICE)
            if old and old != candidate:
                point(self.previous, old)
        except BaseException:
            print('发布失败，正在恢复切换前的配置', file=sys.stderr)
            if switched:
                if self.unit.exists():
                    systemctl('stop', SERVICE)
                point(self.current, old)
                point(self.previous, previous)
                if original is None:
                    self.unit.unlink(missing_ok=True)
                else:
                    write_file(self.unit, original)
                systemctl('daemon-reload')
            if not had_link:
                point(self.data, None)
            if active:
                start()
            raise
        print('正在使用', candidate.name, '· 数据目录', root)
        try:
            self.prune()
        except (OSError, ValueError) as error:
            print('服务已启动，清理旧版本未完成 ·', error, file=sys.stderr)

    def backup(self):
        root = self.data_root()
        active, _ = self.check_service()
        if active:
            systemctl('stop', SERVICE)
        try:
            snapshots.save(root, self.backups)
        finally:
            if active:
                start()

    def restore(self, release, archive, target, apply):
        root = self.data_root() if apply else None
        if target is not None:
            target = target.absolute()
            if target.exists() or target.is_symlink():
                raise ValueError('恢复目标已存在，请指定新目录')
            for path in (self.app, PROJECT, self.home / 'ThoughtFlowData', self.home / 'data/thoughtflow'):
                if target.resolve().is_relative_to(path):
                    raise ValueError('演练目录必须独立于工程、发布目录和正式库')
        parent = root.parent if apply else target.parent if target else self.app
        with snapshots.verified_copy(release, archive, parent) as stage:
            if target is not None:
                stage.rename(target)
                print('已恢复到新目录', target)
            elif apply:
                if snapshots.metadata(root) != snapshots.metadata(stage):
                    raise ValueError('库号不同，拒绝替换。请改用 --to 恢复到新目录')
                self.replace_data(root, stage)
            else:
                print('演练结束，正式库未改动')

    def replace_data(self, root, stage):
        active, _ = self.check_service()
        saved = root.with_name(root.name + '.before-' + snapshots.stamp())
        if active:
            systemctl('stop', SERVICE)
        moved = installed = False
        try:
            with snapshots.offline(root):
                root.rename(saved)
                moved = True
                stage.rename(root)
                installed = True
            if active:
                start()
        except BaseException:
            if installed:
                if active:
                    systemctl('stop', SERVICE)
                root.rename(stage)
            if moved:
                saved.rename(root)
            if active:
                start()
            raise
        print('恢复完成，原数据保留于', saved)

    def run(self, args):
        if any(folder.resolve().is_relative_to(PROJECT)
               for folder in (self.app, self.backups, self.home / 'ThoughtFlowData', self.home / 'data/thoughtflow')):
            raise ValueError('请将 Git 仓库与发布、数据和备份目录分开')
        if self.releases.resolve() != self.releases or self.backups.resolve() != self.backups:
            raise ValueError('版本或备份路径含符号链接，停止操作')
        self.releases.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.app / '.operation.lock').open('a+b') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('另一项运维操作正在执行') from None
            self.dispatch(args)

    def dispatch(self, args):
        current = self.linked(self.current)
        if args.command == 'status':
            print('当前版本', current or '未安装')
            print('上个版本', self.linked(self.previous) or '无')
            if current:
                print('数据目录', self.data_root())
                for path in sorted(self.managed()):
                    print(path.name, release_info(path)['commit'])
                print('服务', '正常' if self.check_service()[0] and healthy() else '未就绪')
            return
        if args.command == 'install':
            if current:
                raise ValueError('已安装，请改用 deploy.sh 发布新版本')
            self.data_root(first=True)
            self.check_service(first=True)
        elif current is None:
            raise ValueError('请先执行 install.sh')
        if args.command in ('install', 'deploy'):
            optional = args.with_optional or (current is not None and release_info(current)['optional'])
            candidate = prepare(self.releases, args.ref, optional)
            self.activate(candidate, first=current is None)
        elif args.command == 'rollback':
            if args.version:
                if not RELEASE.fullmatch(args.version):
                    raise ValueError('请输入 status.sh 列出的版本目录名')
                candidate = self.releases / args.version
                release_info(candidate)
            else:
                candidate = self.linked(self.previous)
                if not candidate:
                    raise ValueError('没有可回滚的上一版本')
            preflight(candidate)
            self.activate(candidate, first=False)
        elif args.command == 'backup':
            self.backup()
        elif args.command == 'restore':
            self.restore(current, args.archive, args.to, args.apply)


def cli(argv):
    parser = argparse.ArgumentParser(description='ThoughtFlow 单用户 Ubuntu 部署工具')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('install', 'deploy'):
        sub = commands.add_parser(name)
        sub.add_argument('ref', nargs='?', default='HEAD', help='本地 Git 标签或提交，默认 HEAD')
        sub.add_argument('--with-optional', action='store_true', help='同时安装 MCP 和 PDF 扩展')
    commands.add_parser('rollback').add_argument('version', nargs='?', help='默认切回上个版本')
    commands.add_parser('backup')
    commands.add_parser('status')
    restore = commands.add_parser('restore', description='默认只验证副本，不修改正式库')
    restore.add_argument('archive', type=Path, help='备份文件，旁边需有对应 .sha256')
    mode = restore.add_mutually_exclusive_group()
    mode.add_argument('--to', type=Path, help='解包并验证到尚不存在的目录')
    mode.add_argument('--apply', action='store_true', help='替换同库数据，保留旧目录')
    return parser.parse_args(argv)


if __name__ == '__main__':
    os.umask(0o077)
    options = cli(sys.argv[1:])
    if os.geteuid() == 0:
        sys.exit('请用普通 SSH 用户执行，不要使用 sudo')
    if sys.version_info < (3, 12):
        sys.exit('部署脚本需要 Python 3.12 或更高版本')
    try:
        Installation(Path.home().resolve()).run(options)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError,
            sqlite3.Error, tarfile.TarError, EOFError) as error:
        sys.exit(f'ThoughtFlow · {error}')
