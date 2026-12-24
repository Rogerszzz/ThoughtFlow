"""Fast, offline checks for the Linux lifecycle. Never controls the host manager."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from scripts import manage, releases, service
from scripts.copy_workspace import copy_workspace
from scripts.probe import probe
from thoughtflow.store import Error
from thoughtflow.workspace.sync import Workspace, initialize


@unittest.skipUnless(sys.platform == "linux", "Linux service manager")
class Operations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.cfg = self.base / "config/thoughtflow-02"
        self.data = self.base / "个人笔记"
        initialize(self.data)
        self.ws = Workspace(self.data)
        self.info = dict(source=str(self.base / "source"), app=str(self.base / "app"),
                         data=str(self.data), backups=str(self.base / "backups"),
                         port=18819, daily=None, vault=self.ws.store.id)
        self.inst = manage.Installation(self.cfg, self.info)
        self.svc = self.inst.service
        self.inst.service = MagicMock()
        self.inst.service.running.return_value = True
        self.old, self.new, self.prev = [self.release(c * 40) for c in "abc"]
        releases.point(self.inst.app, "current", self.old)
        releases.point(self.inst.app, "previous", self.prev)
        self.note = self.ws.folder / "原文.md"
        self.note.write_text("before\n", encoding="utf8")
        guard = patch("scripts.manage.systemctl", side_effect=AssertionError("unexpected systemctl"))
        guard.start()
        self.addCleanup(guard.stop)

    def release(self, sha):
        dest = self.inst.releases / sha
        for file in (releases.python(dest), dest / "workspace-ui/dist/index.html"):
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        releases.save(dest / releases.STAMP, dict(commit=sha, version="0.2.0-dev", schema=releases.SCHEMA))
        return dest

    def assert_original(self):
        self.assertEqual(self.inst.current(), self.old)
        self.assertEqual(releases.linked(self.inst.app, "previous"), self.prev)
        self.assertFalse(self.inst.journal.exists())
        self.assertEqual(self.note.read_bytes(), b"before\n")

    def test_migration_of_prepared_release_and_failed_first_activation(self):
        from scripts.migrate_workspace import migrate
        # A previous manager may have built a new tree but stamped it as legacy.
        for release in (self.new, self.old):
            stamp = release / releases.STAMP
            releases.save(stamp, dict(releases.read(stamp), schema=releases.LEGACY))
        (self.new / "scripts").mkdir()
        (self.new / "scripts/migrate_workspace.py").touch()
        marker = self.data / releases.MARKER
        old = dict(releases.read(marker), schema=releases.LEGACY)
        releases.save(marker, old)
        (self.data / "vault/commits").mkdir()

        def copy(_release, data, dest):
            return copy_workspace(data, dest)

        def convert(_python, script, data, backup, cwd):
            self.assertEqual((cwd, script), (self.new, "scripts/migrate_workspace.py"))
            self.assertTrue(any(self.inst.backups.glob("*-upgrade-*")))
            migrate(data, backup)

        with patch("scripts.releases.copy", side_effect=copy), patch("scripts.releases.probe"), \
                patch("scripts.releases.run", side_effect=convert), patch("scripts.retention.cleanup"):
            self.inst.service.start.side_effect = [RuntimeError("health"), None, None]
            with self.assertRaisesRegex(RuntimeError, "health"):
                self.inst.maintain("upgrade", self.new)
            self.assertEqual(releases.read(marker), old)
            self.assert_original()
            self.inst.maintain("upgrade", self.new)
            self.assertEqual(self.inst.current(), self.new)
            self.assertEqual(Workspace(self.data).store.id, old["vault"])
            self.assertEqual(len(list(self.inst.backups.glob("migration-*"))), 2)
            with self.assertRaisesRegex(RuntimeError, "迁移前备份"):
                self.inst.maintain("rollback", self.old)

    def test_failed_health_restores_program_and_state(self):
        self.inst.service.start.side_effect = [RuntimeError("health"), None]
        with patch.object(self.inst, "snapshot"), patch("scripts.releases.probe"), self.assertRaisesRegex(
                RuntimeError, "health"):
            self.inst.maintain("upgrade", self.new)
        self.assertEqual([call.args[0] for call in self.inst.service.start.call_args_list], [self.new, self.old])
        self.assert_original()

    def test_review_backup_after_program_rollback(self):
        from thoughtflow.workspace.web import WorkspaceApp
        app = WorkspaceApp(self.ws)
        app.call("access/issue", dict(name="演练", scopes=["notes"]))
        dest = self.base / "copied"
        with patch.object(releases, "python", return_value=sys.executable):
            releases.copy(self.old, self.data, dest)
        self.assertTrue((dest / "runtime/reviews.sqlite").is_file())
        self.assertFalse((dest / "runtime/mcp-access.json").exists())

    def test_build_error_does_not_stop_service(self):
        args = manage.parser().parse_args(["upgrade"])
        with patch.object(self.inst, "prepare", side_effect=RuntimeError("build")), self.assertRaisesRegex(
                RuntimeError, "build"):
            self.inst.dispatch(args)
        self.inst.service.stop.assert_not_called()
        self.assert_original()

    def test_failed_offline_backup_restarts_original(self):
        with patch("scripts.releases.copy", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.inst.maintain("manual")
        self.inst.service.start.assert_called_once_with(self.old)
        self.assert_original()

    def test_probe_invalid_input_cannot_edit_backup(self):
        # The copy has no ID. A bad file is quarantined on the disposable probe only.
        (self.ws.folder / "broken.md").write_text("---\nid: not-an-id\n---\n", encoding="utf8")
        backup = self.base / "saved"
        copy_workspace(self.data, backup)
        def try_copy(*_args):
            probe(backup, self.info["vault"])
        # The web build may not exist yet. Supply only the static asset files required for a scan.
        dist = self.new / "workspace-ui/dist"
        for name in ("app.js", "app.css", "vendor/lute.js", "vendor/vditor.js"):
            (dist / name).parent.mkdir(parents=True, exist_ok=True)
            (dist / name).touch()
        from thoughtflow.workspace.web import make_server
        with patch.object(self.inst, "snapshot", return_value=backup), \
                patch("scripts.probe.make_server", side_effect=lambda ws, port: make_server(ws, port, dist)), \
                patch("scripts.releases.probe", side_effect=try_copy):
            self.inst.maintain("upgrade", self.new)
        self.assertEqual(self.inst.current(), self.new)
        self.assertEqual(self.note.read_bytes(), b"before\n")
        self.assertEqual((backup / "knowledge" / self.note.name).read_bytes(), b"before\n")
        self.assertFalse(list(self.base.glob(".probe-*")))

    def test_interrupted_switch_recovered_only_by_rollback(self):
        self.inst.begin(self.old, True)
        releases.point(self.inst.app, "current", self.new)
        releases.point(self.inst.app, "previous", self.old)
        with self.assertRaisesRegex(RuntimeError, "中断"):
            self.inst.dispatch(manage.parser().parse_args(["upgrade"]))
        self.inst.dispatch(manage.parser().parse_args(["rollback"]))
        self.inst.service.start.assert_called_once_with(self.old)
        self.assert_original()

    def test_stopped_service_remains_stopped(self):
        self.inst.service.running.return_value = False
        with patch.object(self.inst, "snapshot"), patch("scripts.releases.probe"):
            self.inst.maintain("upgrade", self.new)
        self.assertEqual(self.inst.current(), self.new)
        self.inst.service.start.assert_not_called()
        self.inst.service.stop.assert_not_called()

    def test_refuse_nested_paths_unmanaged_or_different_vault(self):
        for data in (self.data / "knowledge/second", self.inst.app / "data", self.inst.backups):
            with self.assertRaises(RuntimeError):
                manage.Installation(self.cfg, dict(self.info, data=str(data)))
        wrong = self.base / "wrong"
        wrong.mkdir()
        with self.assertRaises(RuntimeError):
            releases.validate_data(wrong)
        with self.assertRaises(RuntimeError):
            releases.validate_data(self.data, "va_wrong")
        (self.data / "runtime/demo-vault").touch()
        with self.assertRaises(RuntimeError):
            releases.validate_data(self.data)
        self.assert_original()

    def test_lock_and_unmanaged_link(self):
        with manage.operation(self.cfg), self.assertRaisesRegex(RuntimeError, "正在执行"):
            with manage.operation(self.cfg):
                self.fail("entered twice")
        (self.inst.app / "current").unlink()
        (self.inst.app / "current").symlink_to(self.data)
        with self.assertRaises(RuntimeError):
            self.inst.current()

    def test_reject_custom_unit_and_drop_ins(self):
        file = self.svc.units / service.SERVICE
        file.parent.mkdir(parents=True)
        file.write_text("custom", encoding="utf8")
        props = f"LoadState=loaded\nActiveState=active\nFragmentPath={file}"
        with patch("scripts.service.systemctl", return_value=props), self.assertRaises(RuntimeError):
            self.svc.stop()
        self.assertEqual(file.read_text(), "custom")
        file.write_text(self.svc.service_text(), encoding="utf8")
        with patch("scripts.service.systemctl", return_value=props + "\nDropInPaths=override.conf"), \
                self.assertRaises(RuntimeError):
            self.svc.stop()

    def test_timer_setup_failure_preserves_existing_schedule(self):
        job, timer = self.svc.units / service.JOB, self.svc.units / service.TIMER
        old = self.svc.timer_text("00:30")
        with self.assertRaises(RuntimeError):
            self.svc.timer_text("24:00")
        service.atomic(job, self.svc.backup_text())
        service.atomic(timer, old)
        def ctl(op, *args):
            if op == "show":
                return f"LoadState=loaded\nFragmentPath={self.svc.units / args[0]}"
            if op == "enable" and timer.read_text() != old:
                raise RuntimeError("failed")
        with patch("scripts.service.systemctl", side_effect=ctl), self.assertRaises(RuntimeError):
            self.svc.configure_timer("00:30", "06:00")
        self.assertEqual(timer.read_text(), old)

    @unittest.skipUnless(shutil.which("git"), "Git is needed for fixture generation")
    def test_git_archive_refuses_links_and_preserves_checkout(self):
        src = self.inst.source
        src.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(HOME=str(self.base), GIT_CONFIG_NOSYSTEM="1")
        with patch.dict(os.environ, env, clear=True):
            def git(*args):
                subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                                *args], cwd=src, check=True, capture_output=True)
            git("init")
            (src / "scripts").mkdir()
            (src / "scripts/manage.py").touch()
            (src / "bad").symlink_to("scripts/manage.py")
            git("add", ".")
            git("commit", "-m", "test")
            sha = releases.source_commit(src, local=True)
            with self.assertRaises(RuntimeError):
                releases.build(src, self.inst.releases, sha)
            self.assertFalse((self.inst.releases / sha).exists())
            (src / "scripts/manage.py").write_text("# modified")
            with self.assertRaises(RuntimeError):
                releases.source_commit(src, local=True)
            with self.assertRaises(RuntimeError):
                releases.source_commit(src, commit="--help")
        self.assert_original()
