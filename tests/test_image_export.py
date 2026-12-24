"""Round-trip a single note without collecting other private files."""
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
import json
import tempfile
import threading
import unittest
from urllib.parse import quote
from zipfile import ZipFile

from PIL import Image

from scripts.copy_workspace import copy_workspace
from thoughtflow.workspace import export, images
from thoughtflow.workspace.sync import Workspace, initialize
from thoughtflow.workspace.web import make_server


class AttachmentExport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        root = self.tmp / "demo"
        initialize(root)
        self.ws = Workspace(root)
        self.folder = self.ws.folder
        ui = self.tmp / "ui"
        (ui / "vendor").mkdir(parents=True)
        for asset in ("index.html", "app.js", "app.css", "vendor/lute.js", "vendor/vditor.js"):
            (ui / asset).write_bytes(b"fixture")
        self.server = make_server(self.ws, 0, ui)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        data = BytesIO()
        Image.new("RGB", (3, 2), "green").save(data, "PNG")
        self.raw = data.getvalue()
        self.name = images.save(self.folder, self.raw)
        self.dest = "attachments/" + self.name
        self.path = "实验/记录/含图 示例.md"

    def download(self, note_id):
        client = HTTPConnection(self.server.host, timeout=3)
        try:
            client.request("GET", f"/v2/export/{note_id}.zip")
            response = client.getresponse()
            return response.status, response.headers, response.read()
        finally:
            client.close()

    def test_export_only_referenced_images_preserves_source(self):
        ignored = "../../attachments/" + "a" * 64 + ".jpg"
        body = (f"![一](../../{self.dest})\r\n\r\n![二][ref]\r\n\r\n[ref]: ../../{self.dest}\r\n"
                f"\r\n![外链](https://example.invalid/{self.dest})\r\n"
                f"\r\n`![代码]({ignored})`\r\n\r\n~~~\r\n![示例]({ignored})\r\n~~~\r\n"
                f"\r\n![深度错误](../{ignored})\r\n")
        path = self.folder / self.path
        path.parent.mkdir(parents=True)
        path.write_bytes(("\ufeff---\r\n# comment\r\n---\r\n" + body).encode())
        self.server.app.refresh()
        oid = next(iter(self.ws.notes))
        self.server.app.call("create", {"path": "other.md", "body": "private"})
        status, headers, data = self.download(oid)
        self.assertEqual(status, 200)
        self.assertIn(quote("含图 示例.zip"), headers["Content-Disposition"])
        self.assertEqual(headers["Content-Type"], "application/zip")
        self.assertEqual(len(data), int(headers["Content-Length"]))
        with ZipFile(BytesIO(data)) as bundle:
            self.assertEqual(bundle.namelist(), [self.path, self.dest])
            self.assertEqual(bundle.read(self.path), path.read_bytes())
            self.assertEqual(bundle.read(self.dest), self.raw)
        self.assertEqual(export.references(f"![a][b]\n\n[b]: {self.dest}", "note.md"), [self.name])

    def test_export_over_post_only_proxy(self):
        oid = self.ws.create_note("test.md", f"![图片]({self.dest})")["id"]
        client = HTTPConnection(self.server.host, timeout=5)
        self.addCleanup(client.close)
        headers = {"X-ThoughtFlow": "local", "Content-Type": "application/json",
                   "Origin": "http://" + self.server.host}
        client.request("POST", "/v2/export", json.dumps({"id": oid}), headers)
        response = client.getresponse()
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Content-Type"), "application/zip")
        with ZipFile(BytesIO(response.read())) as archive:
            self.assertEqual(archive.read(self.dest), self.raw)
            self.assertEqual(archive.read("test.md"), (self.folder / "test.md").read_bytes())

    def test_export_rejects_missing_and_invalid_assets(self):
        oid = self.ws.create_note("test.md", f"![缺图]({self.dest})")["id"]
        self.assertEqual(self.download("../../runtime/private")[0], 404)
        self.assertEqual(self.download("nt_" + "1"*32)[0], 404)
        (self.folder / self.dest).write_bytes(b"not an image")
        self.assertEqual(self.download(oid)[0], 404)
        (self.folder / self.dest).unlink()
        status, headers, data = self.download(oid)
        self.assertEqual(status, 404)
        self.assertNotIn("Content-Disposition", headers)
        self.assertIn("图片", data.decode())

    def test_backup_restores_images_and_markdown_verbatim(self):
        note = self.ws.create_note(self.path, f"![图](../../{self.dest})")
        backup = self.tmp / "backup"
        restored = self.tmp / "restored"
        copy_workspace(self.ws.store.root, backup)
        copy_workspace(backup, restored)
        ws = Workspace(restored)
        ws.sync()
        self.assertEqual(ws.read_note(note["id"])["body"], note["body"])
        self.assertEqual((ws.folder / self.path).read_bytes(), (self.folder / self.path).read_bytes())
        self.assertEqual(images.read(ws.folder, self.name), self.raw)
        self.assertEqual(len(ws.notes), 1)
