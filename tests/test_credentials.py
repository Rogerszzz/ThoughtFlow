"""Persistence and isolation of per-model credentials. No real provider or user config."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.copy_workspace import copy_workspace
from thoughtflow.server import file_lock
from thoughtflow.store import Error
from thoughtflow.workspace.mentor import Mentor
from thoughtflow.workspace.sync import initialize, Workspace
from thoughtflow.workspace.web import WorkspaceApp


class CredentialTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.base = Path(sandbox.name)
        self.root = self.base / "个人库"
        self.config = self.base / "配置"
        self.path = self.config / "thoughtflow/secrets.json"
        env = patch.dict(os.environ, XDG_CONFIG_HOME=str(self.config), THOUGHTFLOW_API_KEY="",
                         THOUGHTFLOW_BASE_URL="")
        env.start()
        self.addCleanup(env.stop)
        initialize(self.root)
        self.app = WorkspaceApp(Workspace(self.root))
        self.app.refresh()
        self.ai = self.app.mentor
        self.provider = "https://provider.example/v1"

    def save(self, key="", **overrides):
        options = dict(action="save", name="测试", model="local", base=self.provider, remote=True, key=key)
        self.ai.configure({**options, **overrides})
        return self.ai.state["active"]

    def restart(self):
        self.ai = self.app.mentor = Mentor(self.app)
        return self.ai

    def test_independent_keys_and_rotation(self):
        a = self.save("synthetic-a")
        b = self.save("synthetic-b", model="second")
        self.assertEqual(self.restart().connection()[1], "synthetic-b")
        self.ai.configure(dict(action="select", id=a))
        self.assertEqual(self.ai.connection()[1], "synthetic-a")
        self.save(id=a, name="改名", base=self.provider + "/")
        self.assertEqual(self.restart().connection()[1], "synthetic-a")
        self.save("synthetic-rotated", id=a)
        self.assertEqual(self.restart().connection()[1], "synthetic-rotated")
        self.assertNotIn(b"synthetic-a", self.path.read_bytes())
        self.assertNotIn("synthetic-", json.dumps(self.app.call("state", {})))
        self.assertNotIn(b"synthetic-", self.ai.path.read_bytes())
        self.assertEqual(self.ai.credential(self.ai.profile(b)), ("synthetic-b", "stored"))
        self.assertEqual([p["credentialSource"] for p in self.ai.public()["profiles"]], ["stored"] * 2)
        if os.name == "posix":
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_clear_delete_and_destination_change(self):
        a = self.save("secret-a")
        b = self.save("secret-b")
        with self.assertRaises(Error):
            self.save("cannot-set-both", id=a, clear=True)
        self.save(id=a, clear=True)
        self.assertEqual(self.restart().connection()[1], "")
        self.assertNotIn(b"secret-a", self.path.read_bytes())
        self.save("new-key", id=a)
        self.save(id=a, base="https://other.example/v1")
        self.assertEqual(self.restart().connection()[1], "")
        self.save(id=a)
        self.assertEqual(self.restart().connection()[1], "")
        self.assertNotIn(b"new-key", self.path.read_bytes())
        self.ai.configure(dict(action="delete", id=b))
        self.assertNotIn(b"secret-b", self.path.read_bytes())
        self.assertEqual(self.restart().keys, {})

    def test_environment_is_only_a_matching_fallback(self):
        with patch.dict(os.environ, THOUGHTFLOW_API_KEY="env-only", THOUGHTFLOW_BASE_URL=self.provider + "/"):
            p = self.save()
            self.assertFalse(self.path.exists())
            self.assertEqual(self.ai.public()["profiles"][0]["credentialSource"], "environment")
            self.save("stored-first", id=p)
            self.assertEqual(self.restart().connection()[1], "stored-first")
            self.save(id=p, clear=True)
            self.assertEqual(self.restart().connection()[1], "env-only")
            self.assertNotIn(b"env-only", self.path.read_bytes())
            self.save(id=p, base=self.provider + "/different")
            self.assertEqual(self.restart().connection()[1], "")

    def test_restored_copy_and_tampered_address_do_not_inherit_key(self):
        pid = self.save("source-only")
        other = self.base / "副本"
        copy_workspace(self.root, other)
        clone = WorkspaceApp(Workspace(other)).mentor
        with self.assertRaises(Error):
            clone.connection()
        clone.configure(dict(action="save", id=pid, name="copy", model="local", remote=True,
                             base=self.provider, key="copy-only"))
        self.assertEqual(self.restart().connection()[1], "source-only")
        self.assertEqual(Mentor(clone.app).connection()[1], "copy-only")
        self.ai.profile(pid)["base"] = "https://different.example/v1"
        with self.assertRaises(Error):
            self.ai.connection()
        self.ai.commit()
        with self.assertRaises(Error):
            self.restart().connection()

    def test_old_profile_and_missing_store_fail_closed(self):
        pid = self.save("temporary")
        self.path.unlink()
        self.assertFalse(self.restart().public()["profiles"][0]["hasKey"])
        with self.assertRaisesRegex(Error, "密钥"):
            self.ai.connection()
        self.save("replacement", id=pid)
        self.assertEqual(self.restart().connection()[1], "replacement")

    def test_demo_does_not_save_keys(self):
        store = self.app.ws.store
        (store.runtime / "demo-vault").write_bytes(store.id.encode())
        self.restart()
        self.save("demo-only")
        self.assertEqual(self.ai.connection()[1], "demo-only")
        self.assertFalse(self.path.exists())
        with self.assertRaises(Error):
            self.restart().connection()

    def test_corrupt_store_is_isolated_and_not_overwritten(self):
        pid = self.save("original")
        for raw in (b'{"key":"partial-secret"', b'{"version":2,"keys":{}}', b'{"version":1,"keys":{"bad":1}}'):
            self.path.write_bytes(raw)
            self.assertTrue(self.restart().public()["credentialError"])
            self.assertNotIn("partial-secret", json.dumps(self.ai.public()))
            with self.assertRaises(Error):
                self.ai.connection()
            with self.assertRaises(Error):
                self.save("attempt", id=pid)
            self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(self.app.call("state", {})["catalog"], [])

    def test_not_inside_workspace(self):
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.root / "knowledge")):
            with self.assertRaises(Error):
                self.save("forbidden")
        self.assertFalse(list(self.root.rglob("secrets.json")))

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_insecure_files_rejected(self):
        pid = self.save("original")
        self.path.chmod(0o644)
        self.assertTrue(self.restart().public()["credentialError"])
        self.path.chmod(0o600)
        other = self.base / "other"
        os.link(self.path, other)
        self.assertTrue(self.restart().public()["credentialError"])
        self.path.unlink()
        self.path.symlink_to(other)
        self.assertTrue(self.restart().public()["credentialError"])
        with self.assertRaises(Error):
            self.save("attempt", id=pid)
        self.assertIn(b"original", other.read_bytes())

    def test_failed_writes_preserve_profile_and_secret(self):
        pid = self.save("original")
        token = self.ai.token
        for target in ("thoughtflow.workspace.credentials._write", "thoughtflow.workspace.mentor.atomic"):
            with patch(target, side_effect=OSError("disk full")), self.assertRaises(Error):
                self.save("replacement", id=pid, name="discard")
            self.assertEqual(self.ai.token, token)
            self.assertEqual(self.ai.profile(pid)["name"], "测试")
            self.assertEqual(self.ai.connection()[1], "original")
            self.assertNotIn(b"replacement", self.path.read_bytes())
        self.assertEqual(self.restart().connection()[1], "original")
        with file_lock(self.path.with_suffix(".lock"), "busy"), self.assertRaises(Error):
            self.save("busy", id=pid)
        self.assertEqual(self.restart().connection()[1], "original")
