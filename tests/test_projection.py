"""Single-file paths, read-only projections and the offline legacy boundary."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from scripts.copy_workspace import copy_workspace
from scripts.migrate_workspace import migrate
from thoughtflow.store import Error, dumps
from thoughtflow.workspace import files, links
from thoughtflow.workspace.graph import due
from thoughtflow.workspace.mentor import ZONE
from thoughtflow.workspace.sync import Workspace, initialize, LEGACY, MARKER
from thoughtflow.workspace.web import WorkspaceApp, WorkspaceServer


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "个人库"
        initialize(self.root)
        self.ws = Workspace(self.root)
        self.path = self.ws.folder / "原文.md"
        self.path.write_bytes(b"original")
        self.app = WorkspaceApp(self.ws)
        self.app.refresh()
        self.oid = next(iter(self.ws.notes))

    def refresh(self):
        self.app.call("graph/start", {})
        self.app.graph.worker.join(10)
        state = self.app.call("graph/status", {})
        self.assertFalse(state["running"])
        return state

    def test_idle_and_single_operations_are_targeted(self):
        token = self.app.call("state", {})
        with patch.object(files, "inventory", side_effect=AssertionError("full inventory")), \
                patch.object(self.ws, "graph", side_effect=AssertionError("graph read")), \
                patch.object(links, "graph", side_effect=AssertionError("graph build")):
            server = type("Server", (), {"app": self.app})()
            for _ in range(50):
                WorkspaceServer.service_actions(server)
            doc = self.app.call("read", dict(id=self.oid))
            self.app.call("save", dict(id=self.oid, base=doc["rev"], body="new text"))
            self.assertEqual(self.app.call("search", dict(text="new"))[0]["id"], self.oid)
            self.assertFalse(self.app.call("search", dict(text="original")))
            self.assertNotIn("graph", self.app.call("state", token))
            self.app.call("create", dict(path="子目录/第二篇.md", body="[[原文]]"))
        self.assertEqual(list(p.name for p in (self.root / "vault").iterdir()), ["vault.json"])

    def test_bounded_indexing_and_late_search_excerpt(self):
        self.path.write_bytes(self.path.read_bytes()+b"\n"+b"data "*1000+b"context marker")
        spooled = tempfile.SpooledTemporaryFile
        with patch("tempfile.SpooledTemporaryFile", side_effect=lambda **opts: spooled(
                max_size=32, dir=opts["dir"])):
            self.ws.sync(rebuild=True, write_ids=False)
        self.assertIn("context marker", self.ws.search("marker")[0]["summary"])

    def test_graph_damage_and_failed_refresh_preserve_core(self):
        for bad in (None, b"{", b'{"schema":2}'):
            if bad is None:
                self.ws.snapshot.unlink()
            else:
                self.ws.snapshot.write_bytes(bad)
            doc = self.app.call("read", dict(id=self.oid))
            self.app.call("save", dict(id=self.oid, base=doc["rev"], body=doc["body"]+" word"))
            self.assertTrue(self.ws.search("word"))
            self.assertFalse(self.refresh()["stale"])
            self.assertEqual(len(self.ws.graph()["nodes"]), 1)
        before = self.ws.snapshot.read_bytes()
        self.path.write_bytes(self.path.read_bytes() + b" update")
        with patch.object(links, "graph", side_effect=OSError("build failed")), self.assertLogs(level="WARNING"):
            self.assertIn("失败", self.refresh()["result"])
        self.assertEqual(self.ws.snapshot.read_bytes(), before)
        self.assertEqual(len(self.ws.search("update")), 1)
        self.assertFalse(self.refresh()["stale"])
        stamp = self.ws.snapshot.stat().st_mtime_ns
        with patch.object(links, "graph", side_effect=AssertionError("unnecessary")):
            self.assertIn("无变化", self.refresh()["result"])
        self.assertEqual(stamp, self.ws.snapshot.stat().st_mtime_ns)

    def test_graph_schedule_persists_catches_up_and_disables(self):
        when = datetime(2026, 12, 24, 3, tzinfo=ZONE)
        schedule = dict(time="03:00", mode="weekly", weekday=4, ai=False)
        self.assertEqual(due(schedule, when), (when+timedelta(days=7)).isoformat())
        with patch("thoughtflow.workspace.graph.clock", return_value=when):
            self.app.call("graph/settings", schedule)
        restart = WorkspaceApp(Workspace(self.root))
        restart.refresh()
        graph = restart.graph
        graph.tick(when)
        self.assertIsNone(graph.worker)
        extra = self.ws.folder / "新增.md"
        extra.write_bytes(b"no header")
        graph.tick(when + timedelta(days=8))
        graph.worker.join(10)
        self.assertEqual(extra.read_bytes(), b"no header")
        self.assertEqual(len(restart.ws.notes), 2)
        self.assertEqual(graph.status()["due"], (when+timedelta(days=14)).isoformat())
        planned = dict(schedule, mode="daily")
        with patch("thoughtflow.workspace.graph.clock", return_value=when):
            graph.configure(planned)
        self.assertEqual(graph.status()["due"], (when+timedelta(days=1)).isoformat())
        extra.unlink()
        graph.tick(when+timedelta(days=1))
        graph.worker.join(10)
        self.assertEqual(len(restart.ws.notes), 1)
        graph.configure(dict(schedule, mode="manual"))
        self.assertIsNone(graph.status()["due"])
        with self.assertRaises(Error):
            graph.configure(dict(schedule, time="25:61"))
        with self.assertRaises(Error):
            graph.configure(dict(schedule, ai=True))

    def test_refresh_does_not_hold_editor_lock_or_publish_obsolete_snapshot(self):
        waiting, finish = Event(), Event()
        old = self.ws.snapshot.read_bytes()
        self.path.write_bytes(self.path.read_bytes() + b" changed")
        original = links.graph

        def slow(*args):
            waiting.set()
            finish.wait(5)
            return original(*args)

        with patch.object(links, "graph", side_effect=slow) as build, self.assertLogs(level="WARNING"):
            self.app.call("graph/start", {})
            self.assertTrue(waiting.wait(3))
            first = self.app.graph.worker
            self.app.call("graph/start", {})
            self.assertIs(first, self.app.graph.worker)
            doc = self.app.call("read", dict(id=self.oid))
            self.app.call("save", dict(id=self.oid, base=doc["rev"], body="latest"))
            finish.set()
            first.join(10)
            self.assertEqual(build.call_count, 1)
        self.assertEqual(self.ws.snapshot.read_bytes(), old)
        self.assertTrue(self.ws.search("latest"))

    def test_partial_sync_protects_inaccessible_subtree_and_duplicate_ids(self):
        bad = self.ws.folder / "权限.md"
        bad.write_bytes(b"no read")
        original = files.read

        def read(folder, name, stamp):
            if name == bad.name:
                raise PermissionError("unreadable")
            return original(folder, name, stamp)

        with patch.object(files, "read", side_effect=read):
            self.app.refresh()
            self.assertEqual(self.app.call("state", {})["errors"][0]["path"], bad.name)
            self.assertTrue(self.ws.search("original"))
        self.app.refresh()
        self.assertFalse(self.ws.errors)
        self.assertEqual(len(self.ws.notes), 2)
        with patch("os.scandir", side_effect=PermissionError("directory")):
            with self.assertRaises(PermissionError):
                self.app.refresh()
        self.assertEqual(len(self.ws.notes), 2)
        self.assertTrue(self.ws.search("original"))
        bad.write_bytes(self.path.read_bytes())
        self.refresh()
        self.assertEqual(len(self.ws.errors), 2)
        self.assertEqual(self.ws.graph()["nodes"], [])
        self.assertFalse(self.ws.search("original"))
        bad.unlink()
        self.assertFalse(self.refresh()["stale"])
        self.assertEqual(len(self.ws.search("original")), 1)

    def test_legacy_migration_requires_backup_and_preserves_original(self):
        marker = self.root / MARKER
        data = dict(json.loads(marker.read_bytes()), schema=LEGACY)
        marker.write_bytes(dumps(data).encode())
        before = self.path.read_bytes()
        history = self.root / "vault/notes" / self.oid / "000001-0123456789ab.md"
        history.parent.mkdir(parents=True)
        meta = dict(id=self.oid, workspace=dict(path=self.path.name, previous=["旧文件名.md"]))
        history.write_bytes(("---\n"+dumps(meta)+"\n---\nold").encode())
        log = self.root / "vault/commits/000000000001.json"
        log.parent.mkdir()
        log.write_bytes(b"old log")
        backup = self.root.parent / "旧备份"
        with self.assertRaises(Error):
            Workspace(self.root)
        with patch("scripts.migrate_workspace.copy_workspace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                migrate(self.root, backup)
        self.assertEqual(json.loads(marker.read_bytes()), data)
        self.ws.catalog.unlink()  # An actual legacy workspace has no current-file catalog.
        migrate(self.root, backup)
        self.assertEqual(json.loads((backup / MARKER).read_bytes()), data)
        self.assertEqual((backup / log.relative_to(self.root)).read_bytes(), log.read_bytes())
        self.assertEqual(self.path.read_bytes(), before)
        ws = Workspace(self.root)
        (ws.folder / "来源.md").write_bytes("[[旧文件名]]".encode())
        self.assertEqual(ws.scan()["edges"], 1)
        self.assertEqual(history.read_bytes(), (backup / history.relative_to(self.root)).read_bytes())
        new = self.root.parent / "新备份"
        copy_workspace(self.root, new)
        self.assertFalse((new / "vault/commits").exists())
        self.assertFalse((new / "runtime/catalog.sqlite").exists())
        self.assertEqual(Workspace(new).scan()["edges"], 1)
