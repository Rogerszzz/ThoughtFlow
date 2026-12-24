"""Attachment acceptance in a disposable workspace, without a frontend build."""
import base64
from http.client import HTTPConnection
from importlib.util import find_spec
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import tempfile
import threading
import unittest
from unittest.mock import patch

from thoughtflow.store import Error, digest

ENABLED = all(find_spec(name) for name in ("yaml", "markdown_it", "mdurl", "PIL"))
if ENABLED:
    from PIL import Image
    from thoughtflow.workspace import files, images
    from thoughtflow.workspace.sync import Workspace, initialize
    from thoughtflow.workspace.web import make_server


def picture(fmt="PNG", color="red", **args):
    stream = BytesIO()
    Image.new("RGB", (12, 8), color).save(stream, format=fmt, **args)
    return stream.getvalue()


@unittest.skipUnless(ENABLED, "requires requirements-workspace.txt")
class ImageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "图片 测试"
        initialize(self.root)
        self.folder = self.root / "knowledge"
        self.directory = self.folder / "attachments"
        self.raw = picture()
        self.name = digest(self.raw) + ".png"

    def test_original_bytes_private_dedup_and_no_catalog_entries(self):
        for fmt, ext in (("PNG", "png"), ("JPEG", "jpg"), ("WEBP", "webp"), ("GIF", "gif")):
            with self.subTest(fmt=fmt):
                data = picture(fmt)
                name = images.save(self.folder, data)
                self.assertEqual(name, digest(data) + "." + ext)
                self.assertEqual(images.read(self.folder, name), data)
                path = self.directory / name
                stamp = files.stamp_of(path.stat())
                self.assertEqual(images.save(self.folder, data), name)
                self.assertEqual(files.stamp_of(path.stat()), stamp)
                self.assertEqual(path.stat().st_nlink, 1)
                if os.name == "posix":
                    self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(len(list(self.directory.iterdir())), 4)
        self.assertEqual(files.inventory(self.folder), {})

    def test_upload_rejects_bad_content_limits_and_forged_metadata(self):
        encoded = base64.b64encode(self.raw).decode("ascii")
        for payload in ({}, {"data": 42}, {"data": "%%%"},
                        {"data": encoded, "name": "../custom.png"},
                        {"data": "data:image/png;base64," + encoded}):
            with self.subTest(payload=list(payload)), self.assertRaises(Error):
                images.upload(self.folder, payload)
        for bad in (b"", b"<svg></svg>", self.raw[:20], picture("BMP"), picture("JPEG")[:-10]):
            with self.subTest(length=len(bad)), self.assertRaises(Error):
                images.save(self.folder, bad)
        with patch.object(images, "MAX_BYTES", 4), self.assertRaises(Error) as large:
            images.upload(self.folder, {"data": encoded})
        self.assertEqual(large.exception.status, 413)
        animated = picture("GIF", save_all=True, append_images=[Image.new("RGB", (12, 8), "blue")])
        for key, limit in (("MAX_PIXELS", 100), ("MAX_FRAMES", 1)):
            with patch.object(images, key, limit), self.assertRaises(Error) as large:
                images.save(self.folder, animated)
            self.assertEqual(large.exception.status, 413)
        self.assertFalse(self.directory.exists())
        with patch.object(images.os, "fsync", side_effect=OSError()), self.assertRaises(Error):
            images.save(self.folder, self.raw)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_tampered_image_is_never_returned_or_replaced(self):
        self.directory.mkdir()
        path = self.directory / self.name
        changed = picture(color="green")
        path.write_bytes(changed)
        with self.assertRaises(Error):
            images.read(self.folder, self.name)
        with self.assertRaises(Error):
            images.save(self.folder, self.raw)
        self.assertEqual(path.read_bytes(), changed)
        for data in (self.raw, b"<svg></svg>"):
            wrong = digest(data) + ".jpg"
            (self.directory / wrong).write_bytes(data)
            with self.assertRaises(Error):
                images.read(self.folder, wrong)

    def test_reject_linked_directory_or_file(self):
        other = self.base / "外部"
        other.mkdir()
        outside = other / self.name
        outside.write_bytes(self.raw)
        try:
            self.directory.symlink_to(other, target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks unavailable")
        with self.assertRaises(Error):
            images.read(self.folder, self.name)
        with self.assertRaises(Error):
            images.save(self.folder, picture(color="green"))
        self.assertEqual(list(other.iterdir()), [outside])
        self.directory.unlink()
        self.directory.mkdir()
        file = self.directory / self.name
        for link in (os.symlink, os.link):
            link(outside, file)
            with self.assertRaises(Error):
                images.read(self.folder, self.name)
            with self.assertRaises(Error):
                images.save(self.folder, self.raw)
            file.unlink()
        self.assertEqual(outside.read_bytes(), self.raw)

    def test_image_http_upload_and_read(self):
        dist = self.base / "ui"
        (dist / "vendor").mkdir(parents=True)
        for asset in ("index.html", "app.js", "app.css", "vendor/lute.js", "vendor/vditor.js"):
            (dist / asset).touch()
        server = make_server(Workspace(self.root), 0, dist)
        self.addCleanup(server.server_close)
        runner = threading.Thread(target=server.serve_forever, args=(0.02,))
        runner.start()
        self.addCleanup(runner.join)
        self.addCleanup(server.shutdown)

        def request(path, body=None, **extra):
            conn = HTTPConnection(server.host, timeout=5)
            headers = {"Origin": "http://" + server.host, "X-ThoughtFlow": "local",
                       "Content-Type": "application/json", **extra}
            try:
                conn.request("POST" if body else "GET", path, json.dumps(body) if body else None, headers)
                response = conn.getresponse()
                return response.status, response.headers, response.read()
            finally:
                conn.close()

        url = "/v2/images/"
        upload = {"data": base64.b64encode(self.raw).decode("ascii")}
        for headers in ({"Origin": "https://example.invalid"}, {"X-ThoughtFlow": ""},
                        {"Authorization": "Bearer example"}):
            self.assertEqual(request(url + "upload", upload, **headers)[0], 403)
        self.assertFalse(self.directory.exists())
        status, _, body = request(url + "upload", upload)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["name"], self.name)
        for headers in ({"Origin": "https://example.invalid"}, {"X-ThoughtFlow": ""},
                        {"Authorization": "Bearer example"}, {"Content-Type": "text/plain"}):
            self.assertEqual(request(url + "read", {"name": self.name}, **headers)[0], 403)
            self.assertEqual(request("/v2/export", {"id": "nt_" + "2" * 32}, **headers)[0], 403)
        self.assertEqual(request(url + "read", {"name": "../" + self.name})[0], 404)
        self.assertEqual(request(url + "read", {"path": self.name})[0], 422)
        status, headers, body = request(url + "read", {"name": self.name})
        self.assertEqual((status, body), (200, self.raw))
        self.assertEqual(headers["Content-Type"], "image/png")
        status, headers, body = request(url + self.name)
        self.assertEqual((status, body), (200, self.raw))
        self.assertEqual(headers["Content-Type"], "image/png")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertEqual(request(url + self.name, Host="example.invalid")[0], 403)
        for path in ("../" + self.name, "%2e%2e/" + self.name, self.name.upper(), "a.md",
                     "missing.png", "0" * 64 + ".png", self.name + ".svg", self.name + "/test"):
            with self.subTest(path=path):
                self.assertEqual(request(url + path)[0], 404)
        self.assertEqual(request("/knowledge/attachments/" + self.name)[0], 404)
