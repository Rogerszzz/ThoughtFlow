"""Isolated clients, review decisions and real Markdown writes, with no model service."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from thoughtflow.store import Error

ENABLED = all(find_spec(dep) for dep in ("yaml", "markdown_it", "mdurl"))
if ENABLED:
    from scripts.copy_workspace import copy_workspace
    from thoughtflow.workspace.examples import create_demo
    from thoughtflow.workspace.sync import Workspace, initialize
    from thoughtflow.workspace.web import WorkspaceApp, make_server


@unittest.skipUnless(ENABLED, "requires requirements-workspace.txt")
class MCPTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "book"
        initialize(self.root)
        self.ws = Workspace(self.root)
        self.a = self.ws.folder / "输入整形.md"
        self.a.write_bytes("\ufeff---\r\n# 保留\r\ntags: [笔记]\r\n---\r\n正文\r\n".encode())
        self.b = self.ws.folder / "系统模态.md"
        self.b.write_bytes("固有频率".encode())
        self.app = WorkspaceApp(self.ws)
        self.rescan()
        self.oid = next(n["id"] for n in self.app.data["nodes"] if n["path"] == self.a.name)
        self.other = next(n["id"] for n in self.app.data["nodes"] if n["path"] == self.b.name)
        self.grant = self.app.call("access/issue", dict(name="测试", scopes=["notes", "submit", "memory"]))
        self.client = self.app.gateway.client(self.grant["token"])

    def rescan(self):
        self.ws.scan()
        self.app._publish()

    def tool(self, name, **args):
        if name.startswith("propose_"):
            args.setdefault("reason", "核对与原主题的关系")
        return self.app.gateway.call_tool(self.client, name, args)

    def review(self, action, **args):
        return self.app.call("review/" + action, args)

    def preview(self, draft, **args):
        return self.review("detail", id=draft["draft_id"], **args)

    def decide(self, d, **kwargs):
        return self.review("approve", id=d["id"], ticket=d["ticket"], **kwargs)["result"]

    def test_mcp_http_and_web_boundary(self):
        dist = self.root.parent / "dist"
        (dist / "vendor").mkdir(parents=True)
        for rel in ("index.html", "app.js", "app.css", "vendor/lute.js", "vendor/vditor.js"):
            (dist / rel).touch()
        server = make_server(self.ws, 0, dist)
        self.addCleanup(server.server_close)
        runner = threading.Thread(target=server.serve_forever, args=(0.02,))
        runner.start()
        self.addCleanup(runner.join)
        self.addCleanup(server.shutdown)
        issued = server.app.call("access/issue", dict(name="只读", scopes=["notes"]))
        key = issued["token"]
        self.assertNotIn(key, server.app.gateway.path.read_text(encoding="utf8"))
        self.assertNotIn("hash", str(server.app.call("access/clients", {})))

        def request(method="tools/list", params=None, *, token=key, extra=None, path="/mcp",
                    verb="POST", notify=False, raw=None):
            headers = {"Content-Type": "application/json", **(extra or {})}
            if token:
                headers["Authorization"] = "Bearer " + token
            body = dict(jsonrpc="2.0", method=method, params=params or {})
            if not notify:
                body["id"] = "client-1"
            conn = HTTPConnection(server.host, timeout=3)
            try:
                conn.request(verb, path, raw or json.dumps(body).encode(), headers)
                r = conn.getresponse()
                data = r.read()
                return r.status, json.loads(data) if data else None
            finally:
                conn.close()

        self.assertEqual(request(token=None)[0], 401)
        self.assertEqual(request(verb="GET")[0], 405)
        self.assertEqual(request(extra={"Origin": "https://untrusted.invalid"})[0], 403)
        self.assertEqual(request(extra={"MCP-Protocol-Version": "bad"})[0], 400)
        self.assertEqual(request(raw=b"{")[0], 400)
        self.assertEqual(request("initialize", {"protocolVersion": "2025-06-18"})[1]
                         ["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(request("notifications/initialized", notify=True), (202, None))
        self.assertEqual(request("ping")[1]["result"], {})
        self.assertEqual(request("review/approve")[1]["error"]["code"], -32601)
        self.assertEqual(request(path="/v2/review/list", extra={"Origin": "http://" + server.host,
                                                               "X-ThoughtFlow": "local"})[0], 403)
        self.assertEqual({t["name"] for t in request()[1]["result"]["tools"]},
                         {"read_note", "search_notes", "list_directories", "get_graph_overview", "get_related_notes"})
        for name in ("propose_update", "get_memory", "review/approve", "review/list", "access/issue"):
            self.assertTrue(request("tools/call", dict(name=name))[1]["result"]["isError"])
        self.assertEqual(request("tools/call", dict(name="propose_note"), notify=True,
                                 token=self.grant["token"]), (202, None))
        self.assertEqual(server.app.reviews.pending, 0)
        server.app.call("access/revoke", dict(id=issued["id"]))
        self.assertEqual(request()[0], 401)
        self.assertEqual(request(token=self.grant["token"])[0], 200)

    def test_mcp_preview_and_confirmation_in_discovery(self):
        def discover(method):
            message = dict(jsonrpc="2.0", id=1, method=method)
            return self.app.gateway.rpc(self.grant["token"], message)["result"]

        guide = discover("initialize")["instructions"]
        descriptions = {t["name"]: t["description"] for t in discover("tools/list")["tools"]
                        if t["name"].startswith("propose_")}
        self.assertEqual(set(descriptions), {"propose_note", "propose_update", "propose_links", "propose_memory"})
        # A client may surface the server instructions or only the selected tool.
        for name, prompt in [("initialize", guide), *descriptions.items()]:
            with self.subTest(name=name):
                for rule in ("禁止自动归档", "用户主动指定", "完整正文", "明确确认提交", "重新预览并确认"):
                    self.assertIn(rule, prompt)
        for rule in ("合并后全文", "仅限本次预览", "网页批准", "不把提问当作已掌握的知识"):
            self.assertIn(rule, guide)
        self.assertIn("单独确认", descriptions["propose_memory"])
        self.assertIn("只传新增段落", descriptions["propose_update"])
        self.assertEqual(self.app.reviews.pending, 0)

    def test_mcp_read_limits_and_paths(self):
        (self.ws.folder / "空目录").mkdir()
        (self.ws.folder / ".private").mkdir()
        dirs = self.tool("list_directories", limit=1)
        self.assertEqual(dirs, dict(items=[dict(path="", notes=2)], next_offset=1))
        self.assertEqual(self.tool("list_directories", offset=1)["items"], [dict(path="空目录", notes=0)])
        note = self.tool("read_note", note_id=self.oid, limit=1)
        self.assertEqual((note["content"], note["next_offset"]), ("正", 1))
        self.assertEqual(self.tool("read_note", note_id=self.oid, offset=1)["content"], "文\n")
        self.assertEqual(self.tool("search_notes", query="固有频率")["items"][0]["id"], self.other)
        for path in ("../out.md", "vault/test.md", "/absolute.md", ".env", "输入整形.MD", "X.md/../Y.md"):
            with self.assertRaises(Error):
                self.tool("propose_note", path=path, content="说明")
        for args in (dict(query=1), dict(path="x"), dict(limit=True), dict(limit=51)):
            with self.assertRaises(Error):
                self.tool("search_notes", **args)
        with self.assertRaises(Error):
            self.tool("propose_update", note_id=self.oid, base_rev=3, content="未读取")
        with self.assertRaises(Error):
            self.tool("propose_memory", key="太长", content="a"*4001)
        with self.assertRaises(Error):
            self.app.call("access/demo", {})
        self.assertEqual(self.app.reviews.pending, 0)
        self.b.unlink()
        self.rescan()
        with self.assertRaises(Error):
            self.tool("read_note", note_id=self.other)
        self.assertFalse(self.tool("search_notes", query="固有频率")["items"])

    def test_mcp_proposals_deduplicate_and_merge(self):
        args = dict(path="待定/输入整形.md", content="新的实验内容", request_id="conversation-01")
        draft = self.tool("propose_note", **args)
        self.assertEqual(draft["similar"][0]["id"], self.oid)
        self.assertEqual(draft["draft_id"], self.tool("propose_note", **args)["draft_id"])
        self.assertFalse(self.tool("search_notes", query="新的实验内容")["items"])
        self.assertFalse((self.ws.folder / "待定").exists())
        for change in (dict(content="改动"), dict(request_id="02", content="不同")):
            with self.assertRaises(Error):
                self.tool("propose_note", **{**args, **change})
        original = self.preview(draft)
        with self.assertRaises(Error):
            self.decide(original, merge_id=self.oid)
        merged = self.preview(draft, merge_id=self.oid)
        self.assertIn("正文\n\n", merged["after"])
        actual = self.decide(merged, merge_id=self.oid, body=merged["after"] + "，已核实", comment="合并")
        self.assertEqual(actual["id"], self.oid)
        self.assertIn("# 保留\r\n", self.a.read_bytes().decode())
        self.assertTrue(self.a.read_bytes().endswith("正文\r\n\r\n新的实验内容，已核实".encode()))
        self.assertFalse((self.ws.folder / "待定").exists())
        self.assertEqual(self.preview(draft)["result"], actual)
        self.assertEqual(self.tool("propose_note", **args)["state"], "approved")
        with self.assertRaises(Error):
            self.review("reject", id=original["id"])
        self.assertEqual(self.app.call("state", {})["pending"], 0)

    def test_mcp_stale_previews_and_external_edit(self):
        update = self.tool("propose_update", note_id=self.oid, base_rev=self.ws.read_note(self.oid)["rev"], content="拟替换", mode="replace")
        first = self.preview(update)
        self.a.write_bytes(self.a.read_bytes()+"外部修改".encode())
        with self.assertRaises(Error):
            self.decide(first)
        self.rescan()
        with self.assertRaises(Error):
            self.decide(first, confirmed=True)
        current = self.preview(update)
        self.assertTrue(current["stale"])
        self.assertIn("外部修改", current["before"])
        with self.assertRaises(Error):
            self.decide(current)
        final = self.decide(current, confirmed=True, body=current["before"] + "\n修改后")
        self.assertTrue(self.ws.read_note(final["id"])["body"].endswith("外部修改\n修改后"))
        self.assertNotEqual(final["rev"], current["rev"])

    def test_mcp_links_revalidate_and_reject(self):
        proposal = self.tool("propose_links", note_id=self.oid, base_rev=self.ws.read_note(self.oid)["rev"], target_ids=[self.other])
        d = self.preview(proposal)
        self.assertFalse(self.app.data["edges"])
        preview = self.review("references", path="示例/新笔记.md", body="[模态](../系统模态.md)")
        self.assertEqual(preview["links"][0]["target"], self.other)
        self.assertFalse(self.app.data["edges"])
        self.b.rename(self.b.with_name("新模态.md"))
        self.rescan()
        with self.assertRaises(Error):
            self.decide(d)
        d = self.preview(proposal)
        self.assertTrue(d["stale"])
        with self.assertRaises(Error):
            self.decide(d, confirmed=True, body="链接删了")
        self.decide(d, confirmed=True)
        self.assertIn("[[/新模态|新模态]]", self.a.read_text(encoding="utf8"))
        self.assertTrue(self.tool("get_graph_overview")["stale"])
        self.app.call("graph/start", {})
        self.app.graph.worker.join(10)
        self.assertEqual(self.tool("get_graph_overview")["markdown"], 1)
        self.assertEqual(self.tool("get_related_notes", note_id=self.other)["items"][0]["direction"], "incoming")
        self.assertEqual(self.tool("get_related_notes", note_id=self.oid)["items"][0]["direction"], "outgoing")
        for target in (self.oid, self.other):
            with self.assertRaises(Error):
                self.tool("propose_links", note_id=self.oid, base_rev=self.ws.read_note(self.oid)["rev"], target_ids=[target])
        draft = self.tool("propose_update", note_id=self.oid, base_rev=self.ws.read_note(self.oid)["rev"], content="不要")
        self.a.unlink()
        self.rescan()
        self.assertIn("blocked", self.preview(draft))
        self.review("reject", id=draft["draft_id"], comment="已删除")
        self.assertEqual(self.preview(draft)["comment"], "已删除")
        self.assertFalse(self.a.exists())

    def test_mcp_memory_scopes_and_backup(self):
        grant = self.app.call("access/issue", dict(name="偏好", scopes=["memory", "submit"]))
        self.client = self.app.gateway.client(grant["token"])
        with self.assertRaises(Error):
            self.tool("search_notes")
        d = self.tool("propose_memory", key="学习方式", content="先图后文")
        self.assertFalse(self.tool("get_memory")["items"])
        self.decide(self.preview(d), body="先给图")
        with self.assertRaises(Error):
            self.tool("propose_memory", key="学习方式", content="未指定版本")
        pending = self.tool("propose_memory", key="学习方式", content="再给案例", base_rev=1)
        copy = self.root.parent / "restored"
        copy_workspace(self.root, copy)
        replica = WorkspaceApp(Workspace(copy))
        self.assertEqual(replica.call("access/clients", {}), [])
        self.assertFalse((copy / "runtime/mcp-access.json").exists())
        self.assertEqual(replica.reviews.pending, 1)
        self.assertEqual(replica.reviews.memory()[0]["body"], "先给图")
        self.assertEqual(replica.call("review/detail", dict(id=d["draft_id"]))["state"], "approved")
        restarted = WorkspaceApp(Workspace(self.root))
        self.assertEqual(restarted.gateway.client(grant["token"])["id"], self.client["id"])
        self.decide(self.preview(pending))
        with self.assertRaises(Error):
            self.review("forget", key="学习方式", rev=1)
        self.review("forget", key="学习方式", rev=2)
        self.assertFalse(self.tool("get_memory")["items"])
        self.assertEqual(replica.reviews.memory()[0]["body"], "先给图")
        fresh = self.tool("propose_memory", key="学习方式", content="由浅入深")
        self.assertEqual(self.decide(self.preview(fresh))["rev"], 3)
        with self.assertRaises(Error):
            self.review("forget", key="学习方式", rev=1)

    def test_mcp_concurrent_decisions_create_once(self):
        draft = self.tool("propose_note", path="原建议.md", content="新笔记")
        d = self.preview(draft)
        with ThreadPoolExecutor(2) as pool:
            calls = [pool.submit(self.decide, d, path="最终目录/新标题.md") for _ in range(2)]
        self.assertEqual(sum(isinstance(c.exception(), Error) for c in calls), 1)
        self.assertEqual(self.review("list", state="approved")["counts"]["approved"], 1)
        self.assertFalse((self.ws.folder / "原建议.md").exists())
        note = self.preview(draft)["result"]
        self.assertGreater(note["rev"], 0)
        self.assertEqual(self.tool("read_note", note_id=note["id"])["content"], "新笔记")

    def test_mcp_demo_four_drafts(self):
        root = self.root.parent / "demo"
        create_demo(root)
        app = WorkspaceApp(Workspace(root))
        app.refresh()
        for _ in range(2):
            self.assertEqual(len(app.call("access/demo", {})), 4)
        self.assertEqual(app.reviews.pending, 4)
        self.assertEqual(len(app.data["nodes"]), 19)
        self.assertEqual({row["kind"] for row in app.call("review/list", {})["items"]},
                         {"note", "update", "memory", "links"})
        for row in app.call("review/list", {})["items"]:
            detail = app.call("review/detail", dict(id=row["id"]))
            app.call("review/approve", dict(id=row["id"], ticket=detail["ticket"]))
        self.assertEqual(len(app.data["nodes"]), 20)
        self.assertEqual(len(app.data["edges"]), 29)
        app.call("graph/start", {})
        app.graph.worker.join(10)
        self.assertEqual(len(app.data["edges"]), 31)
        self.assertEqual(app.reviews.pending, 0)
        self.assertEqual(len(app.reviews.memory()), 1)
        self.assertEqual([d["state"] for d in app.call("access/demo", {})], ["approved"] * 4)
        self.assertEqual(app.reviews.pending, 0)

    def test_request_alias_replay_after_rejection(self):
        args = dict(path="候选.md", content="同一建议")
        a = self.tool("propose_note", **args, request_id="first")
        b = self.tool("propose_note", **args, request_id="second")
        self.assertEqual(a["draft_id"], b["draft_id"])
        self.review("reject", id=a["draft_id"])
        retry = self.tool("propose_note", **args, request_id="second")
        self.assertEqual(retry["state"], "rejected")
        self.assertEqual(retry["draft_id"], a["draft_id"])
        with self.assertRaises(Error):
            self.tool("propose_note", path=args["path"], content="别的内容", request_id="second")
        self.assertEqual(self.app.reviews.pending, 0)

    def test_interrupted_approval_retry_and_restart(self):
        rev = self.ws.read_note(self.oid)["rev"]
        update = self.tool("propose_update", note_id=self.oid, base_rev=rev, content="只追加一次")
        d = self.preview(update)
        self.b.write_bytes(b"\xff")
        with patch("thoughtflow.workspace.files.inventory", side_effect=AssertionError("directory walk")):
            with patch.object(self.ws, "_index_one", side_effect=OSError("power loss")), self.assertRaises(OSError):
                self.decide(d)
            after = self.a.read_bytes()
            self.assertEqual(self.app.reviews.pending, 1)
            result = self.decide(d)
            self.assertEqual(self.a.read_bytes(), after)
            self.assertNotEqual(result["before_sha"], result["after_sha"])
            self.assertNotIn("body", result)
            self.assertTrue(self.ws.search("只追加一次"))
        new = self.tool("propose_note", path="唯一.md", content="新建内容")
        detail = self.preview(new)
        with patch.object(self.app.reviews, "receipt", side_effect=OSError("interrupted")), self.assertRaises(OSError):
            self.decide(detail)
        before = (self.ws.folder / "唯一.md").read_bytes()
        restart = WorkspaceApp(Workspace(self.root))
        restart.refresh()
        state = restart.call("review/detail", dict(id=new["draft_id"]))
        self.assertEqual(state["state"], "approved")
        self.assertEqual(restart.reviews.pending, 0)
        self.assertEqual((self.ws.folder / "唯一.md").read_bytes(), before)
        self.assertEqual(len(restart.ws.errors), 1)
        self.assertTrue(restart.ws.search("新建内容"))

    def test_interruption_followed_by_external_change_is_blocked(self):
        draft = self.tool("propose_update", note_id=self.oid, base_rev=self.ws.read_note(self.oid)["rev"],
                          content="approval")
        d = self.preview(draft)
        with patch.object(self.app.reviews, "receipt", side_effect=OSError("interrupt")), self.assertRaises(OSError):
            self.decide(d)
        self.a.write_bytes(self.a.read_bytes() + b" external")
        with self.assertRaisesRegex(Error, "人工核对"):
            self.decide(d)
        self.assertEqual(self.a.read_bytes().count(b"approval"), 1)

    def test_mcp_graph_kinds_and_permissions(self):
        self.app.data["edges"] = [dict(source=self.oid, target=self.other, kind="ai", reason="立足模态")]
        self.assertEqual(self.tool("get_graph_overview")["ai"], 1)
        row = self.tool("get_related_notes", note_id=self.other)["items"][0]
        self.assertEqual((row["direction"], row["kind"], row["reason"]), ("related", "ai", "立足模态"))
        with self.assertRaises(Error):
            self.app.gateway.call_tool(dict(scopes=["memory"]), "get_graph_overview", {})

    def test_interrupted_new_file_move_and_existing_destination(self):
        draft = self.tool("propose_note", path="待移动.md", content="不重复创建")
        detail = self.preview(draft)
        dest = self.ws.folder / "待移动.md"
        dest.write_bytes(b"outside")
        with self.assertRaises(Error):
            self.decide(detail)
        with patch.object(self.app.reviews, "receipt", side_effect=OSError("interrupt")), self.assertRaises(OSError):
            self.decide(detail, path="换名.md")
        self.assertEqual(dest.read_bytes(), b"outside")
        moved = (self.ws.folder / "换名.md").rename(self.ws.folder / "外部移动.md")
        with self.assertRaisesRegex(Error, "人工核对"):
            self.decide(detail, path="换名.md")
        self.app.refresh()
        self.assertEqual(self.preview(draft)["result"]["path"], moved.name)
        self.assertFalse((self.ws.folder / "换名.md").exists())
