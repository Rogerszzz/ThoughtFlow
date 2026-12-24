import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.copy_workspace import copy_workspace
from thoughtflow.server import owner
from thoughtflow.store import Error
from thoughtflow.workspace.examples import create_demo
from thoughtflow.workspace.sync import Workspace
from thoughtflow.workspace.web import WorkspaceApp


class DistributionTests(unittest.TestCase):
    def test_copy_offline_preserves_working_files_and_pauses_schedule(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "原始库"
            backup, restored = Path(tmp) / "备份", Path(tmp) / "演练"
            create_demo(root)
            ws = Workspace(root)
            app = WorkspaceApp(ws)
            app._scan(None)
            app.mentor.state["schedule"]["due"] = "2027-01-01T20:00:00+08:00"
            app.mentor.commit()
            pending = ws.folder / "离线笔记.md"
            pending.write_bytes(b"offline")
            with owner(ws.store), self.assertRaises(Error):
                copy_workspace(root, backup)
            self.assertFalse(backup.exists())
            self.assertEqual(copy_workspace(root, backup)["notes"], 20)
            with self.assertRaises(Error):
                copy_workspace(root, backup)
            copy_workspace(backup, restored)
            self.assertEqual(pending.read_bytes(), b"offline")
            self.assertEqual((restored / "knowledge" / pending.name).read_bytes(), b"offline")
            self.assertTrue(json.loads(app.mentor.path.read_bytes())["schedule"]["due"])
            copied = Workspace(restored)
            self.assertEqual(copied.store.id, ws.store.id)
            self.assertIsNone(WorkspaceApp(copied).mentor.state["schedule"]["due"])
            self.assertEqual(copied.scan()["written_ids"], 1)
            self.assertEqual(copied.store.verify()["revisions"], 20)

    def test_copy_rejects_nested_vault(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            create_demo(root)
            with self.assertRaises(Error):
                copy_workspace(root, root / "knowledge/backup")

    def test_cli_entry_points_and_current_version(self):
        def run(*args):
            return subprocess.run([sys.executable, "-m", "thoughtflow", *args], capture_output=True,
                                  timeout=15, check=True, encoding="utf8").stdout
        self.assertEqual(run("--version").strip(), "0.2.0-dev")
        with tempfile.TemporaryDirectory() as tmp:
            prefix = ["--root", tmp, "workspace"]
            self.assertEqual(json.loads(run(*prefix, "demo"))["notes"], 19)
            self.assertEqual(json.loads(run(*prefix, "check"))["revisions"], 19)
            self.assertEqual(json.loads(run(*prefix, "scan"))["written_ids"], 0)
