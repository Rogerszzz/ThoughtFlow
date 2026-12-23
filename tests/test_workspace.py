"""Exercise the opt-in working tree without touching any existing user data."""
from importlib.util import find_spec
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import unquote

from thoughtflow.store import Error, Store, digest

ENABLED = all(find_spec(name) for name in ("yaml", "markdown_it", "mdurl"))
if ENABLED:
    from thoughtflow.workspace import files, links
    from thoughtflow.workspace.sync import Workspace, initialize, MARKER


def cli(*args, env=None):
    return subprocess.run([sys.executable, "-m", "thoughtflow", *map(str, args)],
                          env={**os.environ, "PYTHONUTF8": "1", **(env or {})},
                          encoding="utf-8", capture_output=True, timeout=15)


class WorkspaceCLI(unittest.TestCase):
    def test_no_implicit_root_or_optional_imports(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "default"
            result = cli("workspace", "init", env={"THOUGHTFLOW_HOME": str(home)})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("--root", result.stderr)
            self.assertFalse(home.exists())

    @unittest.skipUnless(ENABLED, "requires requirements-workspace.txt")
    def test_cli_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"

            def ok(*args):
                proc = cli("--root", root, "workspace", *args)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                return json.loads(proc.stdout)

            folder = Path(ok("init")["knowledge"])
            (folder / "笔记.md").write_text("# 输入整形", encoding="utf8")
            self.assertEqual(ok("scan")["written_ids"], 1)
            node = ok("graph")["nodes"][0]
            self.assertEqual(ok("search", "输入整形")[0]["id"], node["id"])
            invalid = cli("--root", root, "workspace", "watch", "--interval", "nan")
            self.assertNotEqual(invalid.returncode, 0)
            self.assertIn("间隔", invalid.stderr)


@unittest.skipUnless(ENABLED, "requires requirements-workspace.txt")
class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "data"
        initialize(self.root)
        self.ws = Workspace(self.root)
        self.folder = self.ws.folder

    def write(self, path, content):
        dest = self.folder / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content if isinstance(content, bytes) else content.encode())
        return dest

    def test_refuse_existing_roots_and_invalid_marker(self):
        existing = Store(self.root.parent / "old")
        for path in (existing.root, existing.vault / "notes", self.folder, self.root):
            with self.assertRaises(Error):
                initialize(path)
        with self.assertRaises(Error):
            Workspace(existing.root)
        self.assertFalse((existing.root / "knowledge").exists())
        (self.root / MARKER).write_bytes(b"{}")
        with self.assertRaises(Error):
            self.ws.scan()

    def test_minimal_yaml_edit_and_idempotence(self):
        raw = ("\ufeff---\r\n# 手工维护\r\ntitle: 'A: B'\r\noptions:\r\n  id: 42\r\n"
               "tags: [motion, 轨迹]\r\n---\r\n$$s^{(4)}=u$$\r\n无末尾换行").encode()
        path = self.write("轨迹/a.md", raw)
        if os.name != "nt":
            path.chmod(0o640)
        report = self.ws.scan()
        self.assertEqual((report["notes"], report["written_ids"], report["edges"]), (1, 1, 0))
        oid = self.ws.graph()["nodes"][0]["id"]
        self.assertRegex(oid, "^nt_[a-f0-9]{32}$")
        self.assertEqual(path.read_bytes(), raw.replace(b"---\r\n", f"---\r\nid: {oid}\r\n".encode(), 1))
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)
        stamp = path.stat().st_mtime_ns
        again = Workspace(self.root).scan()
        self.assertEqual((again["revisions"], again["written_ids"], again["sequence"]), (0, 0, 1))
        self.assertEqual(path.stat().st_mtime_ns, stamp)
        self.assertEqual(self.ws.store.verify()["revisions"], 1)

    def test_existing_id_and_empty_file(self):
        oid = "nt_" + "b" * 32
        text = f'---\nid: "{oid}" # note\n...\n[[空白]]'
        path = self.write("a.md", text)
        blank = self.write("空白.md", "")
        self.assertEqual(self.ws.scan()["written_ids"], 1)
        self.assertEqual(path.read_bytes(), text.encode())
        self.assertEqual(files.parse(blank.read_bytes()).body, "")
        self.assertEqual(self.ws.graph()["edges"][0]["source"], oid)

    def test_bad_inputs_fail_before_writes(self):
        clean = self.write("a.md", "尚未补 ID")
        for raw in (b"---\nid: no\n---\n", b"---\nid: [list]\n---\n", b"---\ntitle: x",
                    b"---\na: 1\na: 2\n---\n", b"---\nfoo: [\n---\n", b"\xff", b"a\0b"):
            with self.subTest(raw=raw):
                bad = self.write("z.md", raw)
                with self.assertRaisesRegex(Error, "z.md"):
                    self.ws.scan()
                self.assertEqual(bad.read_bytes(), raw)
                self.assertEqual(clean.read_bytes(), "尚未补 ID".encode())
        self.assertEqual(self.ws.store.verify()["objects"], 0)

    def test_conflict_on_copy_or_lost_id(self):
        path = self.write("z.md", "原文")
        self.ws.scan()
        saved = self.ws.graph()
        new = self.write("a.md", "new")
        duplicate = self.write("copy.md", path.read_bytes())
        with self.assertRaisesRegex(Error, "重复 ID.*copy.md.*z.md") as caught:
            self.ws.scan()
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(new.read_bytes(), b"new")
        duplicate.unlink()
        path.write_bytes(b"missing original front matter")
        with self.assertRaisesRegex(Error, "原有 ID"):
            self.ws.scan()
        self.assertEqual(self.ws.graph(), saved)
        self.assertEqual(path.read_bytes(), b"missing original front matter")

    def test_move_and_repair_references_without_rewriting_source(self):
        source = self.write("轨迹/四阶 S 形轨迹.md", "[[输入整形#模态|对照]]\n[原文](../输入整形.md#模态)")
        target = self.write("输入整形.md", "阻尼比")
        self.assertEqual(self.ws.scan()["edges"], 1)
        before = self.ws.graph()
        edge = before["edges"][0]
        source_bytes = source.read_bytes()
        (self.folder / "系统动力学").mkdir()
        target = target.rename(self.folder / "系统动力学/输入整形技术.md")
        ws = Workspace(self.root)
        self.assertEqual(ws.scan()["revisions"], 1)
        graph = ws.graph()
        self.assertEqual(graph["edges"], [edge])
        self.assertEqual({i["reason"] for i in graph["issues"]}, {"moved"})
        self.assertEqual({unquote(i["suggested"]) for i in graph["issues"]},
                         {"输入整形技术", "../系统动力学/输入整形技术.md"})
        self.assertEqual(source.read_bytes(), source_bytes)
        self.assertEqual(ws.search("阻尼比")[0]["id"], edge["target"])
        self.assertEqual(ws.search("阻尼比")[0]["path"], "系统动力学/输入整形技术.md")
        prefix = files.parse(source_bytes).prefix
        source.write_bytes((prefix + "[[输入整形技术#模态|对照]]").encode())
        self.assertEqual(ws.scan()["issues"], 0)
        source.write_bytes((prefix + "删除引用").encode())
        self.assertEqual(ws.scan()["edges"], 0)
        target.unlink()
        self.assertEqual(ws.scan()["notes"], 1)
        self.assertEqual(ws.search("阻尼比"), [])
        with ws.store.tx() as tx:
            self.assertEqual(tx.get(edge["target"], 1)["body"], "阻尼比")
            self.assertEqual(tx.get(edge["target"])["rev"], 2)
        self.assertEqual(ws.store.verify()["revisions"], 5)

    def test_relative_path_follows_a_moved_source(self):
        src = self.write("笔记/源.md", "[说明](./a%20b.md#x)")
        self.write("笔记/a b.md", "记录")
        self.ws.scan()
        src.rename(self.folder / "源.md")
        self.assertEqual(self.ws.scan()["edges"], 1)
        self.assertEqual(unquote(self.ws.graph()["issues"][0]["suggested"]), "笔记/a b.md")

    def test_ambiguous_history_does_not_silently_retarget_links(self):
        self.write("源.md", "[[A]]")
        a = self.write("A.md", "first")
        self.ws.scan()
        a.rename(self.folder / "B.md")
        self.write("A.md", "second")
        self.assertEqual(self.ws.scan()["edges"], 0)
        issue = self.ws.graph()["issues"][0]
        self.assertEqual(issue["reason"], "ambiguous")
        self.assertEqual(issue["candidates"], ["A.md", "B.md"])

    def test_namesakes_and_missing_links(self):
        self.write("a/注释.md", "a")
        self.write("b/注释.md", "b")
        self.write("索引.md", "[[注释]] [[b/注释]] [[缺失]]")
        self.assertEqual(self.ws.scan()["edges"], 1)
        graph = self.ws.graph()
        self.assertEqual({i["reason"] for i in graph["issues"]}, {"missing", "ambiguous"})
        self.assertEqual(graph["edges"][0]["target"], self.ws.search("b")[0]["id"])

    def test_markdown_syntax(self):
        text = r"""[[A#锚点|别名]] [[A]] [本地](./a%20b.md#anchor)
![image](file.md) ![[image.md]] [URL](https://example.org/x.md) [[https://example.org/x.md]]
`[[内联代码]]` \[[转义]] $[[公式]]$
$$
[[矩阵]]
$$

```python
print('[[无效]] [测试](fake.md)')
```
"""
        self.assertEqual(links.references(text), [("markdown", "./a b.md"), ("wiki", "A")])

    def test_ignored_files_and_symlinks(self):
        paths = [self.write(p, "x") for p in (".git/a.md", "vault/x.md", "runtime/a.md",
                                               "000001-abcdef012345.md", "b.ipynb")]
        outside = self.root.parent / "outside.md"
        outside.write_bytes(b"external")
        try:
            (self.folder / "link.md").symlink_to(outside)
            (self.folder / "loop").symlink_to(self.folder, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                raise
        self.assertEqual(self.ws.scan()["notes"], 0)
        self.assertTrue(all(p.read_bytes() == b"x" for p in paths))
        self.assertEqual(outside.read_bytes(), b"external")

    def test_readonly_and_hardlink(self):
        path = self.write("a.md", "one")
        path.chmod(0o444)
        try:
            with self.assertRaisesRegex(Error, "只读"):
                self.ws.scan()
        finally:
            path.chmod(0o644)
        try:
            os.link(path, self.root.parent / "external.md")
        except OSError:
            self.skipTest("no hard links on this filesystem")
        with self.assertRaisesRegex(Error, "硬链接"):
            self.ws.scan()
        self.assertEqual(path.read_bytes(), b"one")

    def test_stale_editor_write_is_rejected(self):
        path = self.write("a.md", "one")
        stamp = files.inventory(self.folder)["a.md"]
        path.write_bytes(b"second version")
        with self.assertRaises(Error) as raised:
            files.replace(self.folder, "a.md", stamp, digest(b"one"), b"lost update")
        self.assertEqual(raised.exception.status, 409)
        self.assertEqual(path.read_bytes(), b"second version")
        self.assertFalse(list(self.folder.glob(".thoughtflow-*")))

    def test_editor_round_trip_formula_and_graph(self):
        raw = "\ufeff---\r\ntitle: '不变' # test\r\n---\r\n开头\r\n$$s^{(4)}=0$$\r\n结尾"
        path = self.write("a.md", raw)
        self.write("b.md", "关联")
        self.ws.scan()
        original = path.read_bytes()
        oid = self.ws.graph()["nodes"][0]["id"]
        current = self.ws.read_note(oid)
        self.assertEqual(current["body"], "开头\n$$s^{(4)}=0$$\n结尾")
        body = current["body"].replace("=0", "=u")
        updated = self.ws.save_note(oid, base=current["rev"], body=body)
        self.assertEqual(path.read_bytes(), original.replace(b"=0", b"=u"))
        self.assertEqual(updated["rev"], 2)
        self.assertEqual(self.ws.save_note(oid, base=2, body=body), updated)
        with self.assertRaisesRegex(Error, "版本已变化"):
            self.ws.save_note(oid, base=1, body="stale draft")
        self.ws.save_note(oid, base=2, body=body + "\n[[b]]")
        self.assertIn(b"\r\n[[b]]", path.read_bytes())
        self.assertEqual(self.ws.graph()["edges"][0]["source"], oid)
        self.assertEqual(self.ws.store.verify()["revisions"], 4)

    def test_editor_does_not_overwrite_external_change_or_duplicate(self):
        path = self.write("a.md", "first")
        self.ws.scan()
        oid = self.ws.graph()["nodes"][0]["id"]
        latest = path.read_bytes().replace(b"first", b"VS Code")
        path.write_bytes(latest)
        with self.assertRaisesRegex(Error, "磁盘内容已变化") as error:
            self.ws.save_note(oid, base=1, body="draft")
        self.assertEqual(error.exception.status, 409)
        self.ws.scan()
        self.write("a copy.md", latest)
        with self.assertRaisesRegex(Error, "重复 ID"):
            self.ws.save_note(oid, base=2, body="draft")
        self.assertEqual(path.read_bytes(), latest)
        path.rename(self.folder / "moved.md")
        with self.assertRaisesRegex(Error, "已移动"):
            self.ws.save_note(oid, base=2, body="draft")

    def test_mixed_line_endings_and_header_without_final_newline(self):
        raw = b"one\r\ntwo\nthree"
        note = files.parse(files.parse(raw).bytes())
        self.assertEqual(note.edited("one\n2\nthree").body, "one\r\n2\nthree")
        with self.assertRaisesRegex(Error, "换行符"):
            note.edited("one\nthree")
        header = files.parse(b"---\r\n---")
        empty = files.parse(header.bytes())
        self.assertEqual(empty.edited("hello").bytes(), header.bytes() + b"\r\nhello")

    def test_snapshot_recovery_and_offline_edits(self):
        note = self.write("a.md", "before")
        self.ws.scan()
        old = self.ws.snapshot.read_bytes()
        note.write_bytes(note.read_bytes().replace(b"before", b"after"))
        restarted = Workspace(self.root)
        self.assertEqual(restarted.scan()["revisions"], 1)
        self.assertEqual(restarted.search("before"), [])
        self.assertEqual(len(restarted.search("after")), 1)
        restarted.snapshot.write_bytes(old)
        with self.assertRaisesRegex(Error, "过期"):
            restarted.graph()
        restarted.snapshot.unlink()
        self.assertEqual(restarted.scan()["revisions"], 0)
        self.assertEqual(restarted.graph()["nodes"][0]["rev"], 2)

    def test_debounce_recovery_and_incremental_parsing(self):
        path = self.write("a.md", "unfinished")
        self.write("b.md", "stable")
        events = []
        steps = iter(range(12))

        def simulate(_):
            step = next(steps)
            if step == 0:
                path.write_bytes(b"saved")
            elif step == 4:
                path.write_bytes(path.read_bytes() + b" [[b]]")
            elif step == 6:
                self.write("copy.md", path.read_bytes())
            elif step == 8:
                (self.folder / "copy.md").unlink()
            elif step == 11:
                raise KeyboardInterrupt

        with mock.patch.object(links, "references", wraps=links.references) as parse:
            with self.assertRaises(KeyboardInterrupt):
                self.ws.watch(1, events.append, sleep=simulate)
            self.assertEqual(parse.call_count, 4)
        self.assertEqual([e.get("revisions") for e in events], [2, 1, None, 0])
        self.assertIn("重复 ID", events[2]["error"])
        self.assertEqual(events[-1]["edges"], 1)
        self.assertEqual(self.ws.store.verify()["revisions"], 3)
