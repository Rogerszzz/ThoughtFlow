"""Portable filesystem and native startup acceptance in disposable Chinese paths."""
from contextlib import contextmanager
from http.client import HTTPConnection
from importlib.util import find_spec
import json
import os
from pathlib import Path
import stat
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from thoughtflow.server import owner
from thoughtflow.store import Error, digest

ENABLED = all(find_spec(name) for name in ("yaml", "markdown_it", "mdurl"))
if ENABLED:
    from scripts.copy_workspace import copy_workspace
    from thoughtflow.workspace import files
    from thoughtflow.workspace.examples import create_demo
    from thoughtflow.workspace.sync import Workspace, initialize
    from thoughtflow.workspace.web import DIST, make_server


@unittest.skipUnless(ENABLED, "requires requirements-workspace.txt")
class NativeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "我的 知识库"
        self.folder = self.root / "knowledge"

    def test_direntry_without_windows_identity(self):
        self.folder.mkdir(parents=True)
        name = "运动控制/轨迹.md"
        data = "\ufeff标题\r\n正文\r\n".encode()
        files.create(self.folder, name, data)
        path = self.folder / name
        scan = os.scandir

        def incomplete(entry):
            def entry_stat(*, follow_symlinks=True):
                real = entry.stat(follow_symlinks=follow_symlinks)
                fields = {k: getattr(real, k) for k in dir(real) if k.startswith("st_")}
                fields.update(st_ino=0, st_dev=0, st_nlink=0)
                return SimpleNamespace(**fields)
            return SimpleNamespace(path=entry.path, name=entry.name, stat=entry_stat,
                                   is_file=entry.is_file, is_dir=entry.is_dir, is_symlink=entry.is_symlink)

        @contextmanager
        def windows_scan(directory):
            with scan(directory) as entries:
                yield map(incomplete, entries)

        with patch.object(files.os, "scandir", windows_scan):
            with os.scandir(path.parent) as entries:
                self.assertEqual(next(entries).stat(follow_symlinks=False).st_nlink, 0)
            stamp = files.inventory(self.folder)[name]
        self.assertEqual(stamp, files.stamp_of(os.stat(path, follow_symlinks=False)))
        self.assertEqual(files.read(self.folder, name, stamp), data)
        changed = data + "修改\r\n".encode()
        files.replace(self.folder, name, stamp, digest(data), changed)
        self.assertEqual(path.read_bytes(), changed)
        with self.assertRaises(Error):
            files.replace(self.folder, name, stamp, digest(data), b"stale")
        self.assertEqual(path.read_bytes(), changed)

    def test_real_hard_link(self):
        self.folder.mkdir(parents=True)
        path = self.folder / "原文.md"
        path.write_bytes(b"original")
        try:
            os.link(path, self.base / "外部副本.md")
        except OSError as exc:
            self.skipTest(f"hard links unavailable on test volume: {exc}")
        problems = {}
        self.assertEqual(files.inventory(self.folder, errors=problems), {})
        self.assertIn("硬链接", problems[path.name])
        with self.assertRaises(Error):
            files.replace(self.folder, path.name, files.stamp_of(path.stat()), digest(b"original"), b"new")
        self.assertEqual(path.read_bytes(), b"original")

    def test_real_symlink_and_escape(self):
        self.folder.mkdir(parents=True)
        outside = self.base / "外部.md"
        outside.write_bytes(b"outside")
        with self.assertRaises(Error):
            files.checked_path(self.folder, "../../外部.md")
        link = self.folder / "链接.md"
        try:
            link.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"symlink creation unavailable on test host: {exc}")
        self.assertEqual(files.inventory(self.folder), {})
        with self.assertRaises(Error):
            files.checked_path(self.folder, link.name)
        self.assertEqual(outside.read_bytes(), b"outside")

    def test_reparse_point_even_without_symlink_mode(self):
        sub = self.folder / "目录"
        sub.mkdir(parents=True)
        path = self.folder / "重解析.md"
        path.write_bytes(b"original")
        (sub / "跳过.md").write_bytes(b"hidden")

        def redirected(candidate):
            return SimpleNamespace(st_mode=Path(candidate).lstat().st_mode,
                                   st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)

        with patch.object(files, "attributes", redirected):
            self.assertEqual(files.inventory(self.folder), {})
            with self.assertRaises(Error):
                files.checked_path(self.folder, path.name)

    @contextmanager
    def running(self, root):
        # Support a clean Python-only checkout as well as a built native release.
        dist = DIST
        if not (dist / "index.html").is_file():
            dist = self.base / "网页"
            (dist / "vendor").mkdir(parents=True, exist_ok=True)
            for asset in ("index.html", "app.js", "app.css", "vendor/lute.js", "vendor/vditor.js"):
                (dist / asset).touch()
        ws = Workspace(root)
        with owner(ws.store), make_server(ws, 0, dist) as server:
            thread = threading.Thread(target=server.serve_forever, args=(0.02,))
            thread.start()
            try:
                conn = HTTPConnection(server.host, timeout=5)
                try:
                    conn.request("GET", "/healthz")
                    result = conn.getresponse()
                    self.assertEqual(result.status, 200, server.app.last_error)
                    self.assertTrue(json.loads(result.read())["ok"])
                finally:
                    conn.close()
                yield server.app
            finally:
                server.shutdown()
                thread.join()

    def test_example_startup(self):
        create_demo(self.root)
        with self.running(self.root) as app:
            state = app.call("state", {})
            self.assertTrue(state["catalog"])
            self.assertTrue(state["graph"]["edges"])
            self.assertEqual(state["errorCount"], 0)
            self.assertTrue(app.call("search", {"text": "轨迹"}))

    def test_new_library_external_edit_graph_mcp_review_restore(self):
        initialize(self.root)
        name = "信号处理/加速度频谱.md"
        path = self.folder / name
        with self.running(self.root) as app:
            self.assertEqual(app.call("state", {})["catalog"], [])
            first = app.call("create", dict(path="运动控制/轨迹.md", body="四阶曲线"))
            self.assertTrue((self.folder / first["path"]).is_file())
            # A file dropped into the vault by an external editor.
            path.parent.mkdir()
            raw = "\ufeff---\r\n# 保留注释\r\ntags: [振动]\r\n---\r\n参考 [[轨迹]]\r\n".encode()
            path.write_bytes(raw)
            state = app.call("refresh", {})
            oid = next(n["id"] for n in state["catalog"] if n["path"] == name)
            stamped = path.read_bytes()
            self.assertEqual(stamped.replace(f"id: {oid}\r\n".encode(), b"", 1), raw)
            old = app.call("read", dict(id=oid))
            external = stamped + "外部修改\r\n".encode()
            path.write_bytes(external)
            with self.assertRaises(Error):
                app.call("save", dict(id=oid, base=old["rev"], body="过期修改"))
            self.assertEqual(path.read_bytes(), external)
            app.call("refresh", {})
            self.assertEqual(app.call("search", dict(text="外部修改"))[0]["id"], oid)
            app.call("graph/start", {})
            app.graph.worker.join(10)
            state = app.call("state", {})
            self.assertFalse(state["graphStatus"]["running"])
            self.assertIn(dict(source=oid, target=first["id"], kind="markdown"), state["graph"]["edges"])
            self.assertEqual(path.read_bytes(), external)

            grant = app.call("access/issue", dict(name="测试", scopes=["notes", "submit"]))
            client = app.gateway.client(grant["token"])
            note = app.gateway.call_tool(client, "read_note", dict(note_id=oid))
            self.assertEqual(note["content"], "参考 [[轨迹]]\n外部修改\n")
            draft = app.gateway.call_tool(client, "propose_update", dict(
                note_id=oid, base_rev=note["rev"], content="补充结论", reason="实测结果"))
            preview = app.call("review/detail", dict(id=draft["draft_id"]))
            self.assertEqual(path.read_bytes(), external)
            decision = app.call("review/approve", dict(id=preview["id"], ticket=preview["ticket"]))
            self.assertEqual(decision["state"], "approved")
            approved = external + "\r\n补充结论".encode()
            self.assertEqual(path.read_bytes(), approved)

        backup, restored = self.base / "离线备份", self.base / "恢复副本"
        self.assertEqual(copy_workspace(self.root, backup)["notes"], 2)
        path.write_bytes(b"changed after backup")
        copy_workspace(backup, restored)
        with self.running(restored) as app:
            self.assertEqual((app.ws.folder / name).read_bytes(), approved)
            self.assertEqual(app.call("read", dict(id=oid))["rev"], decision["result"]["rev"])
            self.assertEqual(app.call("search", dict(text="补充结论"))[0]["id"], oid)
            self.assertEqual(app.call("review/detail", dict(id=preview["id"]))["state"], "approved")
            self.assertEqual(app.call("access/clients", {}), [])
