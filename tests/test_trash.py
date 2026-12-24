"""Browser-only removal and recovery in isolated, file-backed workspaces."""
from importlib.util import find_spec
import os
from pathlib import Path
import tempfile
import unittest

from thoughtflow.store import Error

ENABLED = all(find_spec(dep) for dep in ("yaml", "markdown_it", "mdurl"))
if ENABLED:
    from scripts.copy_workspace import copy_workspace
    from thoughtflow.workspace.sync import Workspace, initialize
    from thoughtflow.workspace.web import WorkspaceApp


@unittest.skipUnless(ENABLED, "requires requirements-workspace.txt")
class TrashTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "book"
        initialize(self.root)
        self.app = self.start(self.root)
        self.folder = self.app.ws.folder

    @staticmethod
    def start(root):
        app = WorkspaceApp(Workspace(root))
        app.refresh()
        return app

    def create(self, path, body="内容"):
        return self.app.call("create", dict(path=path, body=body))

    def preview(self, item):
        target = (dict(kind="folder", path=item) if isinstance(item, str)
                  else dict(kind="note", id=item["id"], base=item["rev"]))
        return self.app.call("trash/preview", target)

    def move(self, preview):
        return self.app.call("trash/move", dict(ticket=preview["ticket"]))

    def restore(self, entry):
        return self.app.call("trash/restore", dict(id=entry["id"]))

    def entries(self):
        return self.app.call("trash/list", {})["items"]

    def tool(self, name, **args):
        return self.app.gateway.call_tool(self.client, name, args)

    def test_approved_note_disappears_from_library_and_mcp_without_losing_review(self):
        grant = self.app.call("access/issue", dict(name="测试", scopes=["notes", "submit"]))
        self.client = self.app.gateway.client(grant["token"])
        receipt = self.tool("propose_note", path="复习/误批.md", content="独有检索词", reason="收录")
        draft = self.app.call("review/detail", dict(id=receipt["draft_id"]))
        result = self.app.call("review/approve", dict(id=draft["id"], ticket=draft["ticket"]))["result"]
        oid = result["id"]
        note = self.app.call("read", dict(id=oid, visit=True))
        update = self.tool("propose_update", note_id=oid, base_rev=note["rev"], content="补充", reason="核对")
        source = self.create("入口.md", "[[误批]]")
        self.app.graph.refresh()
        before = self.app.call("state", {})
        self.assertIn(oid, before["recent"])
        self.assertTrue(before["graph"]["edges"])
        self.assertTrue(self.tool("search_notes", query="独有检索词")["items"])

        preview = self.preview(note)
        self.assertEqual((preview["kind"], preview["path"], preview["notes"], preview["incoming"]),
                         ("note", note["path"], 1, 1))
        self.assertEqual(self.entries(), [])
        self.assertEqual(self.tool("read_note", note_id=oid)["content"], note["body"])
        for name in ("trash/preview", "trash/move", "trash/list", "trash/restore"):
            with self.subTest(tool=name), self.assertRaises(Error):
                self.tool(name, ticket=preview["ticket"])

        moved = self.move(preview)
        self.assertFalse((self.folder / note["path"]).exists())
        after = self.app.call("state", dict(token=before["token"], graphToken=before["graphToken"]))
        self.assertEqual([n["id"] for n in after["catalog"]], [source["id"]])
        self.assertNotIn(oid, after["recent"])
        self.assertFalse(after["graph"]["edges"])
        self.assertEqual(self.app.call("search", dict(text="独有检索词")), [])
        self.assertFalse(self.tool("search_notes", query="独有检索词")["items"])
        self.assertFalse(self.tool("get_related_notes", note_id=source["id"])["items"])
        self.assertEqual(self.tool("get_graph_overview")["notes"], 1)
        with self.assertRaises(Error):
            self.tool("read_note", note_id=oid)
        self.assertFalse(any(".thoughtflow-trash" in d["path"] for d in self.tool("list_directories")["items"]))
        self.assertEqual(self.app.call("review/detail", dict(id=draft["id"]))["state"], "approved")
        self.assertIn("blocked", self.app.call("review/detail", dict(id=update["draft_id"])))
        self.app.graph.refresh()
        self.assertEqual(self.app.data["issues"][0]["reason"], "missing")
        self.assertEqual(self.app.ws.read_note(source["id"])["body"], "[[误批]]")

        self.restore(moved)
        self.assertEqual(self.tool("read_note", note_id=oid)["content"], note["body"])
        self.assertNotIn("blocked", self.app.call("review/detail", dict(id=update["draft_id"])))
        self.app.graph.refresh()
        self.assertFalse(self.app.data["issues"])
        self.assertEqual(self.tool("get_related_notes", note_id=source["id"])["items"][0]["id"], oid)

    def test_folder_moves_as_a_unit_and_restores_after_restart(self):
        first = self.create("专题/甲/一.md", "[[二]]")
        second = self.create("专题/乙/二.md")
        sibling = self.create("专题备份/三.md", "[[一]] [[二]]")
        (self.folder / "专题/空目录").mkdir()
        (self.folder / "专题/乙/数据.csv").write_bytes(b"1,2\r\n")
        (self.folder / "attachments").mkdir()
        shared = self.folder / "attachments/原图.png"
        shared.write_bytes(b"shared")
        snapshot = {p.relative_to(self.folder): p.read_bytes()
                    for p in self.folder.rglob("*") if p.is_file()}
        dirs = self.app.call("trash/folders", {})["items"]
        self.assertTrue({"专题", "专题/甲", "专题/乙", "专题/空目录"} <= set(dirs))
        self.assertNotIn("", dirs)
        self.assertNotIn("attachments", dirs)
        preview = self.preview("专题")
        self.assertEqual((preview["notes"], preview["folders"], preview["other"]), (2, 3, 1))
        self.assertEqual(preview["incoming"], 1)  # two references from one external note
        self.assertEqual(self.entries(), [])
        moved = self.move(preview)
        self.assertFalse((self.folder / "专题").exists())
        self.assertEqual(shared.read_bytes(), b"shared")
        self.assertEqual(set(self.app.ws.notes), {sibling["id"]})
        self.app = self.start(self.root)
        self.assertEqual([e["id"] for e in self.entries()], [moved["id"]])
        self.assertEqual(set(self.app.ws.notes), {sibling["id"]})
        self.assertEqual(self.app.call("state", {})["recent"], [sibling["id"]])
        self.assertEqual(self.app.call("trash/folders", {})["items"], ["专题备份"])

        self.restore(moved)
        self.assertTrue((self.folder / "专题/空目录").is_dir())
        for path, body in snapshot.items():
            self.assertEqual((self.folder / path).read_bytes(), body)
        self.assertEqual(set(self.app.ws.notes), {n["id"] for n in (first, second, sibling)})
        self.assertEqual(self.entries(), [])

    def test_empty_folder_and_backup(self):
        path = self.folder / "空"
        path.mkdir()
        entry = self.move(self.preview("空"))
        self.assertEqual(entry["notes"], 0)
        self.assertFalse(path.exists())
        note = self.create("有内容.md")
        deleted = self.move(self.preview(note))
        replica = self.root.parent / "copy"
        copy_workspace(self.root, replica)
        self.app = self.start(replica)
        self.assertFalse(self.app.ws.notes)
        self.restore(deleted)
        self.assertEqual(self.app.ws.read_note(note["id"])["body"], note["body"])
        self.restore(entry)
        self.assertTrue((self.app.ws.folder / "空").is_dir())
        self.assertFalse(path.exists())
        self.assertFalse((self.folder / note["path"]).exists())

    def test_stale_note_and_single_use_confirmation(self):
        note = self.create("实验.md")
        preview = self.preview(note)
        edited = self.app.call("save", dict(id=note["id"], base=note["rev"], body="新内容"))
        with self.assertRaises(Error):
            self.preview(note)
        with self.assertRaises(Error):
            self.move(preview)
        self.assertEqual(self.entries(), [])
        preview = self.preview(edited)
        entry = self.move(preview)
        self.restore(entry)
        with self.assertRaises(Error):
            self.move(preview)
        self.assertEqual(self.app.ws.read_note(note["id"])["body"], "新内容")

    def test_external_changes_cancel_pending_move(self):
        note = self.create("目录/一.md")
        path = self.folder / note["path"]
        one = self.preview(note)
        folder = self.preview("目录")
        edited = path.read_bytes() + b"external edit"
        path.write_bytes(edited)
        for pending in (one, folder):
            with self.assertRaises(Error):
                self.move(pending)
        self.app.refresh()
        pending = self.preview("目录")
        new = self.folder / "目录/新增.txt"
        new.write_bytes(b"not in preview")
        with self.assertRaises(Error):
            self.move(pending)
        self.assertEqual(path.read_bytes(), edited)
        self.assertEqual(new.read_bytes(), b"not in preview")
        self.assertFalse(self.entries())

    def test_restore_never_overwrites_or_duplicates_an_id(self):
        note = self.create("原文.md")
        path = self.folder / note["path"]
        raw = path.read_bytes()
        entry = self.move(self.preview(note))
        path.write_bytes(b"replacement")
        with self.assertRaises(Error):
            self.restore(entry)
        self.assertEqual(path.read_bytes(), b"replacement")
        path.unlink()
        copy = self.folder / "已迁移.md"
        copy.write_bytes(raw)
        self.app.refresh()
        with self.assertRaises(Error):
            self.restore(entry)
        self.assertFalse(path.exists())
        self.assertEqual(copy.read_bytes(), raw)
        self.assertEqual(self.entries()[0]["id"], entry["id"])
        copy.unlink()
        self.app.refresh()
        self.restore(entry)
        self.assertEqual(path.read_bytes(), raw)

    def test_restore_folder_never_merges_with_new_directory(self):
        note = self.create("资料/旧.md")
        entry = self.move(self.preview("资料"))
        other = self.create("资料/新.md")
        with self.assertRaises(Error):
            self.restore(entry)
        self.assertEqual(set(self.app.ws.notes), {other["id"]})
        self.assertFalse((self.folder / note["path"]).exists())
        self.assertEqual(self.entries()[0]["id"], entry["id"])

    def test_reject_root_reserved_and_noncanonical_paths(self):
        self.create("资料/保留.md")
        for part in ("attachments", ".hidden", "vault", "runtime", "node_modules"):
            (self.folder / part).mkdir()
        for path in ("", ".", "..", "../knowledge/资料", "/资料", str(self.folder / "资料"),
                     "资料/..", "资料/../资料", "./资料", "资料/", "资料//", "资料\\..",
                     "资料/保留.md", "attachments", ".thoughtflow-trash", ".hidden", "vault",
                     "runtime", "node_modules", None, 3):
            with self.subTest(path=path), self.assertRaises(Error):
                self.app.call("trash/preview", dict(kind="folder", path=path))
        for action, payload in (("preview", dict(kind="note", path="资料/保留.md")),
                                ("move", dict(path="资料")), ("move", dict(ticket="forged")),
                                ("restore", dict(id="../资料"))):
            with self.subTest(action=action), self.assertRaises(Error):
                self.app.call("trash/" + action, payload)
        self.assertTrue((self.folder / "资料/保留.md").is_file())

    def test_symlink_within_folder_or_in_restore_parent_is_not_followed(self):
        note = self.create("目录/子目录/文档.md")
        original = self.folder / note["path"]
        outside = self.root.parent / "outside"
        outside.mkdir()
        link = original.parent / "跳转"
        try:
            os.symlink(outside, link, target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks unavailable")
        for path in ("目录", "目录/子目录/跳转"):
            with self.subTest(path=path), self.assertRaises(Error):
                self.preview(path)
        link.unlink()
        entry = self.move(self.preview(note))
        original.parent.rename(original.parent.with_name("旧"))
        os.symlink(outside, original.parent, target_is_directory=True)
        with self.assertRaises(Error):
            self.restore(entry)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(self.entries()[0]["id"], entry["id"])

    def test_external_markdown_must_be_indexed_before_folder_can_move(self):
        self.create("合并/原文.md")
        disk = self.folder / "合并/新笔记.md"
        disk.write_bytes(b"not synced")
        with self.assertRaisesRegex(Error, "同步"):
            self.preview("合并")
        self.assertEqual(disk.read_bytes(), b"not synced")
        self.app.refresh()
        self.restore(self.move(self.preview("合并")))
        self.assertEqual(len(self.app.ws.notes), 2)
        self.assertTrue(disk.read_bytes().endswith(b"not synced"))

    def test_catalog_failure_rolls_back_both_directions(self):
        from unittest.mock import patch
        original = self.create("实验/可逆.md")
        path = self.folder / original["path"]
        raw = path.read_bytes()
        with patch.object(self.app.ws, "publish", side_effect=OSError("disk full")):
            with self.assertRaises(Error):
                self.move(self.preview("实验"))
        self.assertEqual(self.entries(), [])
        self.assertEqual(path.read_bytes(), raw)
        entry = self.move(self.preview("实验"))
        with patch.object(self.app.ws, "publish", side_effect=OSError("disk full")):
            with self.assertRaises(Error):
                self.restore(entry)
        self.assertFalse(path.exists())
        self.assertEqual(self.entries()[0]["id"], entry["id"])
        self.restore(entry)
        self.assertEqual(path.read_bytes(), raw)

    def test_reject_redirected_bin(self):
        note = self.create("普通笔记.md")
        outside = self.root.parent / "not-trash"
        outside.mkdir()
        try:
            os.symlink(outside, self.folder / ".thoughtflow-trash", target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks unavailable")
        with self.assertRaises(Error):
            self.move(self.preview(note))
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(self.app.ws.read_note(note["id"])["body"], "内容")
