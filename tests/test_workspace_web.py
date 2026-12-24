"""Local HTTP boundary and disk integration without Node, LAN access or user data."""
from http.client import HTTPConnection
from importlib.util import find_spec
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest

from thoughtflow.store import Error
from thoughtflow.server import owner

ENABLED = all(find_spec(dep) for dep in ("yaml", "markdown_it", "mdurl"))
if ENABLED:
    from thoughtflow.workspace.sync import Workspace, initialize
    from thoughtflow.workspace.web import make_server


@unittest.skipUnless(ENABLED, "requires requirements-workspace.txt")
class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base = Path(tmp.name)
        cls.dist = cls.base / "ui"
        (cls.dist / "vendor").mkdir(parents=True)
        for name in ("index.html", "app.js", "app.css", "vendor/lute.js", "vendor/vditor.js"):
            (cls.dist / name).write_text("local asset", encoding="utf8")

    def setUp(self):
        self.root = self.base / self._testMethodName
        initialize(self.root)
        self.ws = Workspace(self.root)
        self.folder = self.ws.folder
        self.a = self.folder / "输入整形.md"
        self.a.write_text("频率偏差\n", encoding="utf8")
        self.server = make_server(self.ws, 0, self.dist)
        self.addCleanup(self.server.server_close)
        self.app = self.server.app
        self.oid = self.app.data["nodes"][0]["id"]

    def refresh_graph(self):
        self.app.call("graph/start", {})
        self.app.graph.worker.join(10)
        self.assertFalse(self.app.graph.running)

    def test_listener_and_origin_guards(self):
        server = self.server
        self.assertEqual(server.server_address[0], "127.0.0.1")
        runner = threading.Thread(target=server.serve_forever, args=(0.02,))
        runner.start()
        self.addCleanup(runner.join)
        self.addCleanup(server.shutdown)

        def request(path, data=None, **changes):
            conn = HTTPConnection(server.host, timeout=3)
            headers = {"X-ThoughtFlow": "local", "Origin": "http://" + server.host,
                       "Content-Type": "application/json", **changes}
            try:
                if data is None:
                    conn.request("GET", path, headers=headers)
                else:
                    conn.request("POST", path, json.dumps(data), headers)
                response = conn.getresponse()
                self.assertIn("frame-ancestors 'none'", response.getheader("Content-Security-Policy"))
                self.assertNotIn("unsafe-eval", response.getheader("Content-Security-Policy"))
                return response.status, response.read()
            finally:
                conn.close()

        self.assertEqual(request("/"), (200, b"local asset"))
        self.assertEqual(request("/", Host="malicious.invalid")[0], 403)
        self.assertEqual(request("/healthz", Host="malicious.invalid")[0], 403)
        status, result = request("/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(result), {"ok": True, "pid": os.getpid(), "version": "0.2.0-dev"})
        self.app.last_error = "private example path"
        status, result = request("/healthz")
        self.assertEqual(status, 503)
        self.assertFalse(json.loads(result)["ok"])
        self.assertNotIn(b"private", result)
        self.app.last_error = ""
        for path in ("/knowledge/a.md", "/.env", "/../index.html", "/%2e%2e/app.js",
                     "/runtime/workspace-graph.json", "/vault/vault.json", "/v2/read"):
            self.assertEqual(request(path)[0], 404)
        new = {"path": "A.md", "body": "test"}
        for headers in ({"Origin": "https://example.invalid"}, {"X-ThoughtFlow": ""},
                        {"Content-Type": "text/plain"}):
            self.assertEqual(request("/v2/create", new, **headers)[0], 403)
        self.assertFalse((self.folder / "A.md").exists())
        self.assertEqual(request("/v2/unknown", {})[0], 404)
        self.assertEqual(request("/v2/create", new)[0], 200)
        status, result = request("/v2/search", {"text": "频率偏差"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(result)[0]["id"], self.oid)

    def test_no_assets_does_not_mutate_notes(self):
        disk = self.folder / "untouched.md"
        disk.write_bytes(b"test")
        with self.assertRaisesRegex(Error, "npm"):
            make_server(self.ws, 0, self.base / "missing")
        self.assertEqual(disk.read_bytes(), b"test")
        with owner(self.ws.store), self.assertRaises(Error):
            with owner(self.ws.store):
                self.fail("duplicate workspace writer")

    def test_create_and_edit_preserve_metadata_and_search(self):
        note = self.app.call("create", {"path": "轨迹/四阶 S 形轨迹.md", "body": "$x=1$\n\n[[输入整形]]"})
        path = self.folder / note["path"]
        before = path.read_bytes()
        self.assertIn(note["id"].encode(), before)
        state = self.app.call("state", {})
        self.assertEqual(state["recent"], [note["id"]])
        self.assertTrue(state["graphStatus"]["stale"])
        self.assertFalse(state["graph"]["edges"])
        self.refresh_graph()
        state = self.app.call("state", {})
        self.assertEqual(state["graph"]["edges"], [{"source": note["id"], "target": self.oid, "kind": "markdown"}])
        self.assertNotIn("graph", self.app.call("state", {"token": state["token"], "graphToken": state["graphToken"]}))
        edit = {"id": note["id"], "base": note["rev"], "body": note["body"].replace("x=1", "x=2")}
        self.assertNotEqual(self.app.call("save", edit)["rev"], note["rev"])
        self.assertEqual(path.read_bytes(), before.replace(b"x=1", b"x=2"))
        self.assertEqual(self.app.call("search", {"text": "四阶"})[0]["id"], note["id"])
        with self.assertRaises(Error) as conflict:
            self.app.call("save", {**edit, "body": "outdated"})
        self.assertEqual(conflict.exception.status, 409)
        self.assertNotIn(b"outdated", path.read_bytes())
        delta = self.app.call("state", dict(token=state["token"], graphToken=state["graphToken"]))
        self.assertNotIn("graph", delta)
        self.assertNotIn("catalog", delta)
        self.assertEqual(delta["patch"][0]["id"], note["id"])

    def test_reject_invalid_paths_and_collisions(self):
        before = self.a.read_bytes()
        for path in ("输入整形.md", "x/../../escape.md", "C:/x.md", "/tmp/a.md", "CON.md",
                     "a\\b.md", ".git/a.md", "node_modules/x.md", "vault/f.md", "x//a.md",
                     "x/[bad].md", "b:a.md", "x/000001-abcdef123456.md", "x/.", "x.exe", None):
            with self.subTest(path=path), self.assertRaises(Error):
                self.app.call("create", {"path": path, "body": "test"})
        self.assertEqual(self.a.read_bytes(), before)
        self.assertFalse((self.root / "escape.md").exists())
        self.assertEqual(list(self.folder.iterdir()), [self.a])

    def test_create_refuses_symlinked_folder(self):
        outside = self.root / "external"
        outside.mkdir()
        try:
            os.symlink(outside, self.folder / "link", target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks unavailable")
        with self.assertRaises(Error):
            self.app.call("create", {"path": "link/project/file.md", "body": "test"})
        self.assertEqual(list(outside.iterdir()), [])

    def test_manual_refresh_tracks_rename_recent_links_deletion_and_recovery(self):
        self.app.call("create", {"path": "笔记.md", "body": "[[输入整形#原理|整形]]"})
        self.app.call("read", {"id": self.oid, "visit": True})
        moved = self.a.rename(self.folder / "整形技术.md")
        self.refresh_graph()
        state = self.app.call("state", {})
        self.assertEqual(state["graph"]["issues"][0]["reason"], "moved")
        source = next(n for n in state["catalog"] if n["path"] == "笔记.md")
        self.assertEqual(self.app.call("read", {"id":source["id"]})["links"][0]["target"], self.oid)
        with make_server(Workspace(self.root), 0, self.dist) as restarted:
            self.assertEqual(restarted.app.call("state", {})["recent"][0], self.oid)
        duplicate = self.folder / "other.md"
        duplicate.write_bytes(moved.read_bytes())
        self.refresh_graph()
        self.assertIn("重复 ID", self.app.call("state", {})["errors"][0]["reason"])
        with self.assertRaises(Error):
            self.app.call("save", {"id": self.oid, "base": 2, "body": "lost"})
        duplicate.unlink()
        moved.unlink()
        self.refresh_graph()
        after = self.app.call("state", {"token": state["token"]})
        self.assertFalse(after["error"])
        self.assertEqual(self.app.call("read", {"id": source["id"]})["links"], [])
        self.assertEqual(after["graph"]["issues"][0]["reason"], "missing")

    def test_external_changes_reject_stale_save_before_sync(self):
        saved = self.app.call("read", {"id": self.oid})
        external = self.a.read_bytes() + b"VS Code\n"
        self.a.write_bytes(external)
        with self.assertRaisesRegex(Error, "磁盘内容已变化"):
            self.app.call("save", {"id": self.oid, "base": saved["rev"], "body": "discard"})
        self.assertEqual(self.a.read_bytes(), external)
        self.refresh_graph()
        self.assertIn("VS Code", self.app.call("read", {"id": self.oid})["body"])
