"""Linux integration tests. Substitute the user manager, never the Git/HTTP/data paths."""
import contextlib
import hashlib
import http.client
import io
import os
from pathlib import Path
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

from thoughtflow.store import Store

PROJECT = Path(__file__).resolve().parents[1]
SUPPORTED = sys.platform.startswith('linux') and sys.version_info >= (3, 12) and shutil.which('git')
if SUPPORTED:
    import fcntl
    with mock.patch.object(sys, 'path', [str(PROJECT / 'scripts'), *sys.path]):
        import snapshots
        import ubuntu


class UserManager:
    """Interpret the service's working directory and argv, on a test-only local port."""
    def __init__(self, install):
        self.install = install
        self.process = None
        self.fail_next_start = False
        self.failed = False
        self.enabled = False
        self.starts = 0

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.send_signal(signal.SIGINT)
            self.process.wait(8)
        self.process = None
        self.failed = False

    def __call__(self, action, *args):
        active = self.process is not None and self.process.poll() is None
        state = 'active' if active else 'failed' if self.failed or self.process else 'inactive'
        unit = self.install.unit
        if action == 'show':
            if '--value' in args:
                return state
            load = 'loaded' if unit.exists() else 'not-found'
            return (f'ActiveState={state}\nLoadState={load}\nDropInPaths=\n'
                    f'FragmentPath={unit if unit.exists() else ""}')
        if action == 'is-active':
            return state
        if action == 'enable':
            self.enabled = True
        elif action == 'stop':
            self.stop()
        elif action == 'start':
            if self.fail_next_start:
                self.fail_next_start = False
                self.failed = True
                return
            self.starts += 1
            config = dict(line.split('=', 1) for line in unit.read_text().splitlines() if '=' in line)
            cwd = config['WorkingDirectory'].replace('%h', str(self.install.home))
            cmd = [arg.replace('%h', str(self.install.home)) for arg in shlex.split(config['ExecStart'])]
            assert (self.install.data / 'vault/vault.json').is_file()
            # The unit starts on the candidate port before the saved port changes.
            assert cmd[-2] == '--port' and 1 <= int(cmd[-1]) <= 65535
            assert cmd[0] == str(self.install.current / '.venv/bin/python')
            assert cmd[cmd.index('--root') + 1] == str(self.install.data)
            env = {k: v for k, v in os.environ.items() if not k.startswith('THOUGHTFLOW_')}
            self.process = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.DEVNULL, env=env, umask=0o077)
        elif action not in ('daemon-reload', 'reset-failed'):
            raise AssertionError(action)


@unittest.skipUnless(SUPPORTED, 'Ubuntu 部署测试需要 Linux、Python 3.12+ 和 Git')
class Deployment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name) / '临时 home'
        repo = home / 'workspace/ThoughtFlow'
        repo.mkdir(parents=True)
        self.repo = repo
        self.install = ubuntu.Installation(home)
        self.manager = UserManager(self.install)
        self.addCleanup(self.manager.stop)
        with contextlib.closing(socket.socket()) as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        for key, value in [('PROJECT', repo), ('PORT', port), ('systemctl', self.manager)]:
            patch = mock.patch.object(ubuntu, key, value)
            patch.start()
            self.addCleanup(patch.stop)
        mask = os.umask(0o077)
        self.addCleanup(os.umask, mask)
        # Keep this fixture small. check_ubuntu.py separately runs against the complete web tree.
        shutil.copytree(PROJECT / 'thoughtflow', repo / 'thoughtflow',
                        ignore=shutil.ignore_patterns('__pycache__'))
        (repo / 'web/kernel').mkdir(parents=True)
        for name in ('index.html', 'app.js', 'style.css'):
            shutil.copyfile(PROJECT / 'web' / name, repo / 'web' / name)
        (repo / 'web/kernel/pyodide.asm.wasm').write_bytes(b'\0asm')
        shutil.copytree(PROJECT / 'deploy', repo / 'deploy')
        (repo / 'scripts').mkdir()
        shutil.copyfile(PROJECT / 'scripts/check_ubuntu.py', repo / 'scripts/check_ubuntu.py')
        self.git('init', '-q')
        self.commit('0.1.2')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', self.repo, *args], text=True).strip()

    def commit(self, version):
        (self.repo / 'thoughtflow/__init__.py').write_text(f"VERSION = '{version}'\n")
        self.git('add', '.')
        self.git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '-qm', version)
        self.git('tag', 'v' + version)

    def run_op(self, *args):
        self.install.run(ubuntu.cli(list(map(str, args))))

    def note(self, title):
        store = Store(self.install.data)
        with store.tx() as tx:
            tx.put('note', title, body='内容')
        return store.verify()

    def test_release_cycle(self):
        app = self.install
        (self.repo / 'dirty.txt').write_text('untracked')
        (self.repo / 'web/index.html').write_text('dirty')
        self.run_op('install', 'v0.1.2')
        self.assertTrue(self.manager.enabled and ubuntu.healthy(self.install.settings.port))
        self.assertEqual(app.data_root(), app.home / 'data/thoughtflow')
        self.assertFalse((app.current / 'dirty.txt').exists())
        self.assertEqual((app.current / 'web/index.html').read_bytes(),
                         (PROJECT / 'web/index.html').read_bytes())
        self.assertFalse((app.current / '.git').exists())
        self.git('restore', 'web/index.html')
        (self.repo / 'dirty.txt').unlink()
        self.run_op('deploy', 'HEAD')
        self.assertEqual(self.manager.starts, 1)
        expected = self.note('版本切换前')
        self.commit('0.1.3')
        self.run_op('deploy')
        self.assertEqual(app.current.resolve().name, 'v0.1.3')
        self.assertEqual(Store(app.data).verify(), expected)
        self.assertEqual(len(list(app.backups.glob('*.tar.gz'))), 1)
        after = self.note('版本切换后')
        self.run_op('rollback')
        self.assertEqual(app.current.resolve().name, 'v0.1.2')
        self.assertEqual(app.previous.resolve().name, 'v0.1.3')
        self.assertEqual(Store(app.data).verify(), after)
        self.run_op('status')
        self.run_op('rollback', 'v0.1.3')
        self.assertTrue(ubuntu.healthy(self.install.settings.port))

    def test_failed_activation_restores_service_and_links(self):
        app = self.install
        self.run_op('install')
        stats = self.note('原笔记')
        self.commit('0.1.3')
        self.manager.fail_next_start = True
        with self.assertRaisesRegex(RuntimeError, '健康检查'):
            self.run_op('deploy')
        self.assertTrue(ubuntu.healthy(self.install.settings.port))
        self.assertEqual(app.current.resolve().name, 'v0.1.2')
        self.assertFalse(app.previous.is_symlink())
        self.assertEqual(Store(app.data).verify(), stats)
        self.assertEqual(self.manager.starts, 2)

    def test_legacy_and_ambiguous_data(self):
        app = self.install
        old = app.home / 'ThoughtFlowData'
        Store(old)
        ubuntu.write_file(app.unit, app.legacy)
        self.run_op('install')
        self.assertEqual(app.data_root(), old)
        self.assertEqual(app.unit.read_bytes(), app.template)
        self.assertEqual(next(app.backups.glob('*.service')).read_bytes(), app.legacy)
        self.assertFalse((app.home / 'data/thoughtflow').exists())
        self.manager.stop()
        app.data.unlink()
        app.config.unlink()
        Store(app.home / 'data/thoughtflow')
        with self.assertRaisesRegex(ValueError, '两处'):
            self.run_op('install')
        ubuntu.write_file(app.unit, b'custom')
        with self.assertRaisesRegex(ValueError, '自定义'):
            app.check_service(first=True)

    def test_restore_preview_apply_and_failure(self):
        app = self.install
        self.run_op('install')
        first = self.note('备份时')
        cfg = app.home / '.config/thoughtflow/model.env'
        ubuntu.write_file(cfg, b'EXAMPLE=outside')
        self.run_op('backup')
        archive = next(app.backups.glob('*.tar.gz'))
        self.assertEqual(archive.stat().st_mode & 0o077, 0)
        with tarfile.open(archive) as tar:
            self.assertEqual({Path(n).parts[0] for n in tar.getnames()}, {'vault', 'runtime'})
        second = self.note('稍后追加')
        self.run_op('restore', archive)
        target = app.home / '演练'
        self.run_op('restore', archive, '--to', target)
        self.assertEqual(Store(target).verify(), first)
        with self.assertRaisesRegex(ValueError, '已存在'):
            self.run_op('restore', archive, '--to', target)
        self.assertEqual(Store(app.data).verify(), second)
        self.assertEqual(self.manager.starts, 2)
        self.manager.fail_next_start = True
        with self.assertRaisesRegex(RuntimeError, '健康检查'):
            self.run_op('restore', archive, '--apply')
        self.assertEqual(Store(app.data).verify(), second)
        self.assertTrue(ubuntu.healthy(self.install.settings.port))
        self.run_op('restore', archive, '--apply')
        self.assertEqual(Store(app.data).verify(), first)
        saved = next(app.data_root().parent.glob('thoughtflow.before-*'))
        self.assertEqual(Store(saved).verify(), second)
        self.assertEqual(cfg.read_bytes(), b'EXAMPLE=outside')
        self.assertTrue(ubuntu.healthy(self.install.settings.port))

    def test_bad_archive_foreign_vault_and_writer(self):
        app = self.install
        self.run_op('install')
        first = self.note('原始笔记')
        with self.assertRaisesRegex(ValueError, '工作台'):
            snapshots.save(app.data_root(), app.backups)
        foreign = Store(app.home / 'other')
        archive = snapshots.save(foreign.root, app.backups)
        with self.assertRaisesRegex(ValueError, '库号不同'):
            self.run_op('restore', archive, '--apply')
        with archive.open('ab') as file:
            file.write(b'broken')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            self.run_op('restore', archive, '--apply')
        for name, kind in [('../escaped', tarfile.REGTYPE), ('vault/../../escaped', tarfile.REGTYPE),
                           ('vault/link', tarfile.SYMTYPE), ('runtime/alias', tarfile.LNKTYPE)]:
            with tarfile.open(archive, 'w:gz') as tar:
                item = tarfile.TarInfo(name)
                item.type = kind
                item.linkname = '/tmp'
                tar.addfile(item, io.BytesIO())
            snapshots.sidecar(archive).write_text(hashlib.sha256(archive.read_bytes()).hexdigest())
            with self.assertRaisesRegex(ValueError, '不允许'):
                self.run_op('restore', archive, '--apply')
        self.assertEqual(Store(app.data).verify(), first)
        self.assertEqual(self.manager.starts, 1)

    def test_preflight_and_backup_fail_before_switch(self):
        app = self.install
        self.run_op('install')
        (self.repo / 'scripts/check_ubuntu.py').write_text('raise SystemExit(42)')
        self.commit('0.1.3')
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_op('deploy')
        self.assertFalse((app.releases / 'v0.1.3').exists())
        self.assertEqual(self.manager.starts, 1)
        with mock.patch.object(snapshots, 'save', side_effect=OSError('模拟空间不足')):
            with self.assertRaisesRegex(OSError, '空间不足'):
                self.run_op('backup')
        self.assertTrue(ubuntu.healthy(self.install.settings.port))
        self.assertEqual(app.current.resolve().name, 'v0.1.2')
        self.assertEqual(self.manager.starts, 2)

    def test_lock_and_retention(self):
        app = self.install
        self.run_op('install')
        with (app.app / '.operation.lock').open('a+b') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, '正在执行'):
                self.run_op('backup')
        extra = app.releases / 'unmanaged'
        extra.mkdir()
        for version in ['0.1.3', '0.1.4', '0.1.5']:
            self.commit(version)
            self.run_op('deploy')
        self.assertTrue(extra.exists())
        self.assertEqual({p.name for p in app.managed()}, {'v0.1.3', 'v0.1.4', 'v0.1.5'})
        self.assertEqual(app.previous.resolve().name, 'v0.1.4')
        self.assertEqual(app.current.resolve().name, 'v0.1.5')
        self.assertEqual(len(list(app.backups.glob('*.tar.gz'))), 3)

    def test_bad_schema_and_missing_release_are_not_activated(self):
        app = self.install
        self.run_op('install')
        self.note('原始笔记')
        with self.assertRaisesRegex(ValueError, '上一版本'):
            self.run_op('rollback')
        with self.assertRaisesRegex(ValueError, '目录名'):
            self.run_op('rollback', '../data')
        store = self.repo / 'thoughtflow/store.py'
        store.write_text(store.read_text().replace('thoughtflow/1', 'thoughtflow/2'))
        self.commit('0.2.0')
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_op('deploy')
        self.assertEqual(app.current.resolve().name, 'v0.1.2')
        self.assertTrue(ubuntu.healthy(self.install.settings.port))
        self.assertEqual(Store(app.data).verify()['objects'], 1)

    def test_restore_offline_keeps_service_stopped(self):
        app = self.install
        self.run_op('install')
        self.manager.stop()
        self.run_op('backup')
        self.run_op('restore', next(app.backups.glob('*.tar.gz')), '--apply')
        self.assertFalse(ubuntu.healthy(self.install.settings.port))
        self.assertEqual(self.manager.starts, 1)

    def test_first_install_failure_preserves_legacy_data(self):
        app = self.install
        old = Store(app.home / 'ThoughtFlowData')
        ubuntu.write_file(app.unit, app.legacy)
        self.manager.fail_next_start = True
        with self.assertRaisesRegex(RuntimeError, '健康检查'):
            self.run_op('install')
        self.assertFalse(app.current.is_symlink())
        self.assertFalse(app.data.is_symlink())
        self.assertFalse(self.manager.enabled)
        self.assertEqual(app.unit.read_bytes(), app.legacy)
        self.assertEqual(Store(old.root).id, old.id)

    def test_custom_install_persists_across_operations(self):
        home = self.install.home
        app = home / 'opt/自用 软件'
        data = home / 'data1/学习与实验'
        backups = home / 'archive/bak=1'
        with contextlib.closing(socket.socket()) as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        self.run_op('install', '--install-dir', app, '--data-dir', data,
                    '--backup-dir', backups, '--port', port, '--keep-releases', 2)
        config = self.install.config
        original = config.read_bytes()
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)
        self.assertIn(f'INSTALL_DIR={app}', original.decode())
        self.assertTrue(ubuntu.healthy(port))
        self.assertEqual((app / 'data').resolve(), data)
        self.assertEqual(self.install.data_root(), data)
        # Reopen from disk with no CLI overrides, just like separate shell invocations.
        self.install = self.manager.install = ubuntu.Installation(home)
        self.run_op('status')
        self.assertEqual(self.install.settings.port, port)
        before = self.note('单独磁盘上的笔记')
        self.run_op('backup')
        archive = next(backups.glob('*.tar.gz'))
        for version in ('0.1.3', '0.1.4'):
            self.commit(version)
            self.run_op('deploy')
        self.assertEqual({p.name for p in self.install.managed()}, {'v0.1.3', 'v0.1.4'})
        self.run_op('rollback')
        self.assertEqual(self.install.current.resolve().name, 'v0.1.3')
        self.note('备份之后')
        with self.assertRaisesRegex(ValueError, '演练目录'):
            self.run_op('restore', archive, '--to', data / 'copy')
        self.run_op('restore', archive, '--apply')
        self.assertEqual(Store(data).verify(), before)
        self.assertEqual(config.read_bytes(), original)
        self.assertEqual(len(list(backups.glob('*.tar.gz'))), 4)
        self.assertTrue(ubuntu.healthy(port))
        for name in ('apps/thoughtflow', 'data/thoughtflow', 'backups/thoughtflow'):
            self.assertFalse((home / name).exists())

    def test_default_install_upgrades_without_config(self):
        self.run_op('install')
        app = self.install
        saved_config = app.config.read_bytes()
        app.config.unlink()
        before = self.note('兼容旧版 0.1.2')
        self.commit('0.1.3')
        self.run_op('deploy')
        self.assertEqual(app.config.read_bytes(), saved_config)
        self.assertEqual(Store(app.data).verify(), before)
        self.assertEqual(app.settings.keep, 3)
        self.assertEqual(app.data_root(), app.home / 'data/thoughtflow')
        self.assertEqual(app.unit.read_bytes(), app.template)

    def test_invalid_options_do_not_install(self):
        home = self.install.home
        (home / 'alias').symlink_to(home / 'workspace')
        for args in [('--port', '0'), ('--port', '65536'), ('--keep-releases', '1'),
                     ('--install-dir', 'relative'), ('--install-dir', ''),
                     ('--data-dir', self.repo / 'vault'),
                     ('--install-dir', home / 'alias/app'),
                     ('--install-dir', home / 'myapp', '--backup-dir', home / 'myapp/cache'),
                     ('--data-dir', home / 'test', '--backup-dir', home / 'test'),
                     ('--backup-dir', home / 'data'), ('--install-dir', home / 'x%h'),
                     ('--data-dir', str(home) + '/bad\nPORT=0')]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.run_op('install', *args)
        self.assertFalse(self.install.config.exists())
        self.assertFalse(self.install.unit.exists())
        self.assertEqual(self.manager.starts, 0)

    def test_bad_or_changed_config_fails_closed(self):
        self.run_op('install')
        app = self.install
        raw = app.config.read_text()
        before = self.note('不得切换到空库')
        for data in [raw + 'PORT=1234', raw + 'OTHER=bad', 'INSTALL_DIR=/opt/tf',
                     raw.replace('KEEP_RELEASES=3', 'KEEP_RELEASES=0'),
                     raw.replace('DATA_DIR=', 'DATA_DIR=/tmp/mismatch')]:
            app.config.write_text(data)
            with self.assertRaises((ValueError, FileNotFoundError)):
                self.run_op('backup')
        app.config.write_text(raw)
        with self.assertRaisesRegex(ValueError, '已存在'):
            self.run_op('install', '--data-dir', app.home / 'other')
        self.assertEqual(Store(app.data).verify(), before)
        self.assertEqual(self.manager.starts, 1)

    def test_restore_data_on_dedicated_volume(self):
        data = self.install.home / 'volume/managed'
        data.mkdir(parents=True)
        data.parent.chmod(0o555)
        self.addCleanup(data.parent.chmod, 0o755)
        self.run_op('install', '--data-dir', data)
        initial = self.note('独立数据盘')
        self.run_op('backup')
        archive = next(self.install.backups.glob('*.tar.gz'))
        current = self.note('恢复前')
        with mock.patch.object(Path, 'is_mount', return_value=True):
            self.run_op('restore', archive, '--apply')
        saved = next(data.glob('.before-*'))
        self.assertEqual(Store(saved).verify(), current)
        self.assertEqual(Store(data).verify(), initial)
        self.assertTrue(ubuntu.healthy(self.install.settings.port))

    def test_failed_custom_install_leaves_no_config(self):
        app = self.install
        self.manager.fail_next_start = True
        with self.assertRaisesRegex(RuntimeError, '健康检查'):
            self.run_op('install', '--install-dir', app.home / 'custom-app',
                        '--data-dir', app.home / 'custom-data')
        self.assertFalse(app.config.exists())
        self.assertFalse(app.unit.exists())
        self.assertFalse(app.current.is_symlink())
        self.assertFalse(app.data.is_symlink())

    def test_changing_port_preserves_previous_service_on_failure(self):
        self.run_op('install')
        app = self.install
        old_port, original = app.settings.port, app.config.read_bytes()
        with contextlib.closing(socket.socket()) as taken:
            taken.bind(('127.0.0.1', 0))
            taken.listen()
            new_port = taken.getsockname()[1]
            with self.assertRaisesRegex(OSError, '不可用'):
                self.run_op('deploy', '--port', new_port)
            self.assertEqual(self.manager.starts, 1)
            self.assertTrue(ubuntu.healthy(old_port))
        self.manager.fail_next_start = True
        with self.assertRaisesRegex(RuntimeError, '健康检查'):
            self.run_op('deploy', '--port', new_port)
        self.assertEqual(app.config.read_bytes(), original)
        self.assertTrue(ubuntu.healthy(old_port))
        self.run_op('deploy', '--port', new_port)
        self.run_op('status')
        self.assertEqual(app.settings.port, new_port)
        self.assertFalse(app.previous.is_symlink())
        self.assertTrue(ubuntu.healthy(new_port))
        self.assertFalse(ubuntu.healthy(old_port))
        with contextlib.closing(http.client.HTTPConnection('127.0.0.1', new_port, timeout=3)) as client:
            for path in ('/', '/app.js', '/style.css', '/kernel/pyodide.asm.wasm'):
                client.request('GET', path)
                response = client.getresponse()
                self.assertEqual(response.status, 200)
                self.assertTrue(response.read())
            headers = {'Origin': f'http://127.0.0.1:{new_port}', 'X-ThoughtFlow': 'local',
                       'Content-Type': 'application/json'}
            client.request('POST', '/v2/board', b'{}', headers)
            response = client.getresponse()
            self.assertEqual(response.status, 200)
            self.assertIsNone(response.getheader('Set-Cookie'))
            self.assertTrue(response.read())
