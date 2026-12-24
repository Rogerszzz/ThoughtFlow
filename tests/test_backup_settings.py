"""Backup controls must apply to the current owner process and nothing else."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import manage, releases, service
from thoughtflow.store import Error
from thoughtflow.workspace.sync import Workspace, initialize
from thoughtflow.workspace.web import WorkspaceApp


class BackupSettings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=str(self.home / "xdg")))
        self.enterContext(patch("scripts.service.systemctl", side_effect=AssertionError("host service")))
        root = self.home / "库"
        initialize(root)
        self.app = WorkspaceApp(Workspace(root))
        self.policy = dict(daily="04:08", days=14, weeks=6, months=12)

    def managed(self):
        if sys.platform != "linux":
            self.skipTest("requires Linux user services")
        config = manage.config_home()
        store = self.app.ws.store
        info = dict(source=str(self.home / "源码"), data=str(store.root), daily=None,
                    backups=str(self.home / "备份"), vault=store.id, port=17839, app=str(self.home / "程序"))
        self.path = config / manage.INSTANCE
        releases.save(self.path, info)
        self.enterContext(patch.object(manage.Installation, "current", return_value=manage.PROJECT))
        self.state = self.enterContext(patch.object(service.Service, "inspect",
            return_value=dict(ActiveState="active", MainPID=str(os.getpid()))))
        self.timer = self.enterContext(patch.object(service.Service, "configure_timer"))

    def read(self):
        return self.app.call("backup/status", {})

    def write(self, **kw):
        return self.app.call("backup/settings", dict(self.policy, **kw))

    def test_foreground_and_unknown_requests_do_not_install(self):
        self.assertFalse(self.read()["managed"])
        with self.assertRaises(Error):
            self.write()
        with self.assertRaises(Error):
            self.app.call("backup/run", {})
        self.assertFalse((self.home / "xdg").exists())

    def test_backup_settings_round_trip(self):
        self.managed()
        self.assertEqual(self.read(), dict(managed=True, daily=None, days=7, weeks=4, months=6, message=""))
        self.assertEqual(self.write(), dict(managed=True, message="", **self.policy))
        self.timer.assert_called_once_with(None, "04:08")
        self.write(months=2)
        self.timer.assert_called_once()
        self.app = WorkspaceApp(self.app.ws)
        self.assertEqual(self.read()["months"], 2)
        self.write(daily=None)
        self.timer.assert_called_with("04:08", None)
        self.assertIsNone(self.read()["daily"])
        self.assertFalse((self.home / "备份").exists())

    def test_backup_settings_reject_cross_instance(self):
        self.managed()
        original = releases.read(self.path)
        for overrides in [dict(data=str(self.home / "外部库")), dict(vault="another")]:
            releases.save(self.path, dict(original, **overrides))
            self.assertFalse(self.read()["managed"])
            with self.assertRaises(Error):
                self.write()
        releases.save(self.path, original)
        self.state.return_value["MainPID"] = "0"
        with self.assertRaises(Error):
            self.write()
        self.timer.assert_not_called()

    def test_reject_invalid_or_busy_edits(self):
        self.managed()
        raw = self.path.read_bytes()
        for changes in [dict(daily="24:01"), dict(daily="0:00"), dict(daily=0), dict(daily="01:00\n"),
                        dict(days=True), dict(weeks=0), dict(months=121), dict(days="10"), dict(weeks=1.5),
                        dict(path="/tmp/other"), dict(app="other")]:
            with self.subTest(changes=changes), self.assertRaises(Error):
                self.write(**changes)
        with manage.operation(self.path.parent), self.assertRaises(Error):
            self.write()
        self.timer.assert_not_called()
        self.assertEqual(self.path.read_bytes(), raw)

    def test_setting_write_failure_restores_previous_timer(self):
        self.managed()
        raw = self.path.read_bytes()
        with patch.object(manage.Installation, "save", side_effect=OSError("write failed")), self.assertRaises(Error):
            self.write()
        self.timer.assert_called_with("04:08", None)
        self.assertEqual(self.path.read_bytes(), raw)
