from copy import deepcopy
import json
from datetime import datetime, timedelta
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from examples.demo_model import Handler, ThreadingHTTPServer, canned
from thoughtflow.store import Error
from thoughtflow.workspace.examples import create_demo
from thoughtflow.workspace import inference
from thoughtflow.workspace.mentor import Mentor, ZONE, materials, next_run, parse_topics
from thoughtflow.workspace.models import configured_key, validate_url
from thoughtflow.workspace.web import WorkspaceApp
from thoughtflow.workspace.sync import Workspace


class MentorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.demo = create_demo(self.root)
        self.ws = Workspace(self.root)
        self.app = WorkspaceApp(self.ws)
        self.app.refresh()
        self.ai = self.app.mentor
        self.note = self.ws.read_note(self.app.data["nodes"][0]["id"])

    def configure(self, **values):
        opts = dict(action="save", name="测试", model="demo", base="http://127.0.0.1:17841/v1")
        self.call("config", **{**opts, **values})

    def call(self, route, **values):
        return self.app.call("ai/" + route, dict(values, token=self.ai.token))

    def test_demo_not_reseeded_and_ids_independent(self):
        check = (self.demo["notes"], self.demo["edges"], self.demo["issues"])
        self.assertEqual(check, (19, 29, 0))
        with self.assertRaises(Error):
            create_demo(self.root)
        with tempfile.TemporaryDirectory() as other:
            create_demo(Path(other))
            self.assertNotIn(self.note["id"], {n["id"] for n in Workspace(Path(other)).graph()["nodes"]})
        self.assertEqual(self.ws.scan()["changed"], 0)

    def test_local_transport_and_persistent_secrets(self):
        # Keep the sample graph but exercise personal workspace credentials.
        with tempfile.TemporaryDirectory() as config, patch.dict(os.environ, XDG_CONFIG_HOME=config):
            (self.ws.store.runtime / "demo-vault").unlink()
            self.app = WorkspaceApp(self.ws)
            self.app.refresh()
            self.ai = self.app.mentor
            self._exercise_transport()

    def _exercise_transport(self):
        class AuthenticatedModel(Handler):
            def do_POST(self):
                if self.headers.get("Authorization") != "Bearer test-key-only":
                    return self.send_error(401)
                super().do_POST()

        with ThreadingHTTPServer(("127.0.0.1", 0), AuthenticatedModel) as server:
            worker = threading.Thread(target=server.serve_forever, args=(0.02,))
            worker.start()
            try:
                self.configure(base=f"http://127.0.0.1:{server.server_port}/v1", key="test-key-only")
                self.ai = self.app.mentor = Mentor(self.app)
                result = self.call("ask", id=self.note["id"], rev=self.note["rev"], excerpt=self.note["body"][:20],
                                   question="举例", history=[dict(question="为什么", answer="举例说明")])
                self.assertIn("1 轮", result["answer"])
                self.call("run", fullText=True)
                self.ai.worker.join(3)
                report = self.ws.build()
                inference.enrich(self.app, report, {}, lambda msg: None, inference.current_permission(self.app))
                self.assertIn("演示关联", report["edges"][-1]["reason"])
            finally:
                server.shutdown()
                worker.join()
        self.assertNotIn("test-key-only", json.dumps(self.app.call("state", {})))
        self.assertNotIn("test-key-only", self.ai.path.read_text(encoding="utf8"))
        restarted = Mentor(self.app)
        self.assertEqual(restarted.state["history"][0]["status"], "done")
        record = restarted.state["history"][0]
        self.assertEqual(record["read"], 1)
        self.assertEqual(len(record["topics"][0]["refs"]), 1)
        self.assertEqual(len(record["topics"][1]["refs"]), 2)
        self.assertEqual(restarted.connection()[1], "test-key-only")
        self.assertEqual(self.ws.scan()["notes"], 19)

    def test_url_and_key_binding_and_model_switch(self):
        for url in ("http://example.org/v1", "https://user:x@example.org", "http://localhost/?key=1",
                    "https://example.org/v1/chat/completions", "ftp://localhost/a", "http://[invalid"):
            with self.assertRaises(Error):
                validate_url(url, True)
        with self.assertRaises(Error):
            validate_url("https://example.org/v1", False)
        with patch.dict(os.environ, THOUGHTFLOW_API_KEY="demo-only",
                        THOUGHTFLOW_BASE_URL="https://example.org/v1/"):
            self.assertEqual(configured_key("https://example.org/v1"), "demo-only")
            self.assertEqual(configured_key("https://example.org/v2"), "")
        self.configure(key="key-a")
        pid = self.ai.state["active"]
        self.call("schedule", enabled=True, time="18:15")
        self.configure(name="另一个")
        self.assertIsNone(self.ai.state["schedule"]["due"])
        self.assertEqual(self.ai.connection()[1], "")
        self.call("config", action="select", id=pid)
        self.assertEqual(self.ai.connection()[1], "key-a")
        self.configure(id=pid, base="http://127.0.0.1:20000/v1")
        self.assertEqual(self.ai.connection()[1], "")
        self.call("config", action="delete", id=pid)
        self.assertNotIn(pid, self.ai.keys)

    def test_no_api_without_configuration_or_for_stale_or_fabricated_context(self):
        with patch("thoughtflow.workspace.models.complete") as request:
            with self.assertRaises(Error):
                self.call("run")
            self.configure()
            for rev, excerpt in ((self.note["rev"], "不存在的选择"), (self.note["rev"] + 1, self.note["body"])):
                with self.assertRaises(Error):
                    self.call("ask", id=self.note["id"], rev=rev, excerpt=excerpt, question="解释")
            with self.assertRaises(Error):
                self.app.call("ai/run", {"token": "expired"})
            request.assert_not_called()

    def test_inference_does_not_block_notes_and_disallows_stale_responses(self):
        self.configure()
        started, release = threading.Event(), threading.Event()
        def slow(*args):
            started.set()
            release.wait(3)
            return "answer"
        errors = []
        def ask():
            try:
                self.call("ask", id=self.note["id"], rev=self.note["rev"], excerpt=self.note["body"], question="解释")
            except Error as exc:
                errors.append(exc.status)
        with patch("thoughtflow.workspace.models.complete", side_effect=slow):
            worker = threading.Thread(target=ask)
            worker.start()
            self.assertTrue(started.wait(2))
            self.app.call("save", dict(id=self.note["id"], base=self.note["rev"], body="已更新"))
            release.set()
            worker.join(4)
        self.assertEqual(errors, [409])

    def test_daily_claim_catch_up_pause_and_failure(self):
        self.configure()
        early = datetime(2026, 12, 24, 18, 59, tzinfo=ZONE)
        due = early + timedelta(minutes=1)
        self.assertEqual(next_run(early, "19:00"), due.isoformat())
        with patch("thoughtflow.workspace.mentor.clock", return_value=early):
            self.call("schedule", enabled=True, time="19:00")
        with patch("thoughtflow.workspace.models.complete", return_value="invalid") as request:
            self.ai.tick(early)
            request.assert_not_called()
            self.ai.tick(due)
            self.ai.worker.join(3)
            restarted = Mentor(self.app)
            self.assertEqual(restarted.state["history"][0]["status"], "failed")
            restarted.tick(due)
            self.assertEqual(request.call_count, 1)
            self.assertEqual(len(request.call_args.args[3]["notes"]), 19)
            restarted.tick(due + timedelta(days=3))
            restarted.worker.join(3)
            self.assertEqual(request.call_count, 2)
            restarted.call("ai/schedule", dict(token=restarted.token, enabled=False))
            restarted.tick(due + timedelta(days=5))
            self.assertEqual(request.call_count, 2)

    def test_invalid_references_and_interrupted_record(self):
        topic = dict(title="topic", summary="test", kind="深化", why="condition",
                     next="example", sources=[99])
        with self.assertRaises(Error):
            parse_topics(json.dumps({"topics": [topic]}), [{"id": "test"}])
        self.ai.state["history"] = [dict(status="running")]
        self.ai.commit()
        self.assertEqual(Mentor(self.app).state["history"][0]["status"], "failed")

    def run_mentor(self, reply, **opts):
        with patch("thoughtflow.workspace.models.complete", side_effect=reply) as request:
            self.call("run", **opts)
            self.ai.worker.join(4)
            self.assertFalse(self.ai.worker.is_alive())
            return request, self.ai.state["history"][0]

    def test_summary_overview_has_no_body_access_without_permission(self):
        self.configure()
        with patch.object(self.ws, "read_note") as read:
            request, record = self.run_mentor(['{"read":[1]}'], fullText="true")
            read.assert_not_called()
        self.assertEqual(request.call_count, 1)
        overview = request.call_args.args[3]
        self.assertEqual(overview["overview"]["total"], 19)
        self.assertEqual(overview["overview"]["directoryCount"], 3)
        self.assertEqual(len(overview["notes"]), 19)
        self.assertFalse(overview["allowRead"])
        self.assertNotIn("body", overview["notes"][0])
        self.assertNotIn(self.note["id"], json.dumps(overview))
        self.assertEqual(record["status"], "failed")
        self.assertEqual(record["read"], 0)

    def test_read_only_requested_versions_and_skip_oversize(self):
        self.configure()
        graph = self.app.data
        before = deepcopy(graph)
        refs, data = materials(graph, self.app.recent)
        answers = ['{"read":[2,1,3]}', canned(data)]
        bodies = ["甲" * 16000, "乙" * 9000, "丙" * 8000]
        requested = [refs[i] for i in (1, 0, 2)]
        notes = [dict(ref, body=body) for ref, body in zip(requested, bodies)]
        with patch.object(self.ws, "read_note", side_effect=notes) as read:
            request, record = self.run_mentor(answers, fullText=True)
        self.assertEqual([args.args[0] for args in read.call_args_list], [r["id"] for r in requested])
        self.assertEqual(request.call_count, 2)
        self.assertNotIn("fullNotes", request.call_args_list[0].args[3])
        followup = request.call_args.args[3]
        self.assertFalse(followup["allowRead"])
        self.assertEqual(followup["skipped"], [1])
        self.assertEqual(followup["fullNotes"], [
            {"number": 2, "body": bodies[0]}, {"number": 3, "body": bodies[2]}])
        self.assertEqual((record["status"], record["read"], record["count"]), ("done", 2, 19))
        self.assertEqual(record["topics"][1]["refs"], refs[:2])
        self.assertNotIn(bodies[0], self.ai.path.read_text())
        self.assertEqual(self.app.data, before)

    def test_invalid_requests_and_stale_reads_never_send(self):
        self.configure()
        for ids in ([1, 1], [1, 2, 3, 4], [1, 99], [True], ["/etc/file"], [0], []):
            with self.subTest(ids=ids), patch.object(self.ws, "read_note") as read:
                request, record = self.run_mentor([json.dumps({"read": ids})], fullText=True)
                read.assert_not_called()
                self.assertEqual((record["status"], request.call_count), ("failed", 1))
        with patch.object(self.ws, "read_note", return_value=dict(rev=-1, body="新版")):
            request, record = self.run_mentor(['{"read":[1]}'], fullText=True)
            self.assertEqual((record["status"], request.call_count), ("failed", 1))

    def test_schedule_keeps_separate_permission_and_old_scope(self):
        self.configure()
        early = datetime(2026, 12, 24, 18, 59, tzinfo=ZONE)
        with patch("thoughtflow.workspace.mentor.clock", return_value=early):
            self.call("schedule", enabled=True, time="19:00", fullText=True)
        request, record = self.run_mentor(['{"read":[1]}'])
        self.assertEqual((record["read"], request.call_count), (0, 1))
        restarted = Mentor(self.app)
        with patch("thoughtflow.workspace.models.complete", side_effect=lambda *args: canned(args[3])) as request:
            restarted.tick(early + timedelta(minutes=2))
            restarted.worker.join(4)
            record = restarted.state["history"][0]
            self.assertEqual((record["status"], record["trigger"], record["read"]), ("done", "daily", 1))
            restarted.state["schedule"].pop("fullText")
            restarted.tick(early + timedelta(days=2))
            restarted.worker.join(4)
            inputs = request.call_args.args[3]
            self.assertEqual(len(inputs["notes"]), 12)
            self.assertFalse(inputs["allowRead"])
            self.assertNotIn("overview", inputs)
            self.assertNotIn("path", inputs["notes"][0])

    def test_changing_model_during_first_reply_prevents_followup(self):
        self.configure()
        def switch(*args):
            self.configure(name="第二个模型")
            return '{"read":[1]}'
        with patch.object(self.ws, "read_note") as read:
            request, record = self.run_mentor(switch, fullText=True)
            read.assert_not_called()
            self.assertEqual((record["status"], request.call_count), ("failed", 1))

    def test_refresh_never_edits_markdown_and_model_failure_keeps_explicit_graph(self):
        self.configure()
        settings = dict(mode="manual", time="00:00", weekday=1, ai=True, mentorToken=self.ai.token)
        with self.assertRaises(Error):
            self.app.call("graph/settings", settings)
        self.app.call("graph/settings", dict(settings, consent=True))
        raw = self.ws.folder / "无标识.md"
        raw.write_bytes("---\ncomment: 保持原样\n---\n[[加速度频谱]]\n".encode())
        originals = {f: f.read_bytes() for f in self.ws.folder.rglob("*.md")}

        def refresh():
            self.app.call("graph/start", {})
            self.app.graph.worker.join(5)
            self.assertFalse(self.app.graph.running)
            return self.ws.graph()

        with patch("thoughtflow.workspace.models.complete", side_effect=lambda *args: canned(args[3])) as request:
            graph = refresh()
            self.assertEqual(request.call_count, 1)
            self.assertTrue(any(e["kind"] == "ai" for e in graph["edges"]))
            self.assertEqual(refresh(), graph)
            self.assertEqual(request.call_count, 1)
        self.assertEqual({f: f.read_bytes() for f in self.ws.folder.rglob("*.md")}, originals)
        raw.write_bytes(originals[raw] + "追加修改".encode())
        with patch("thoughtflow.workspace.models.complete", side_effect=Error("失败", 502)), self.assertLogs():
            fallback = refresh()
        self.assertEqual(len(fallback["nodes"]), 20)
        self.assertEqual(len(fallback["edges"]), 30)
        self.assertEqual({e["kind"] for e in fallback["edges"]}, {"markdown"})
        self.assertEqual(raw.read_bytes(), originals[raw] + "追加修改".encode())

    def test_invalid_cross_topic_or_unicode_reply(self):
        topic = dict(title="topic", summary="test", kind="关联", why="condition", next="example", sources=[1, 1])
        for item in (topic, dict(topic, sources=[1, 2], why="\udc00")):
            with self.assertRaises(Error):
                parse_topics(json.dumps({"topics": [item]}), [{"id": "a"}, {"id": "b"}])


def sample_graph(count=5):
    nodes = [dict(id=f"n{i}", title=f"推理方法{i}", path=f"数学/推理方法{i}.md", rev=i + 1,
                  sha=str(i), summary="频谱与傅里叶变换", modified=i) for i in range(count)]
    nodes[0].update(path="控制/轨迹.md", title="轨迹", summary="加速度的频谱")
    return dict(nodes=nodes, edges=[dict(source="n0", target="n1", kind="markdown")], issues=[])


class InferenceTests(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ws = SimpleNamespace(store=SimpleNamespace(id="test", root=Path(tmp.name), runtime=Path(tmp.name)))
        self.app = SimpleNamespace(ws=ws, lock=threading.RLock())
        self.ai = self.app.mentor = Mentor(self.app)
        self.config = dict(action="save", name="demo", model="local", base="http://127.0.0.1:17841/v1")
        self.assertEqual(inference.current_permission(self.app), "")
        self.ai.configure(self.config)
        self.consent = inference.current_permission(self.app)
        self.progress = []

    def analyze(self, report, previous=None):
        return inference.enrich(self.app, report, previous or {}, self.progress.append, self.consent)

    def test_unauthorized_and_changed_destination_never_send(self):
        report = sample_graph()
        with patch("thoughtflow.workspace.models.complete") as request:
            inference.enrich(self.app, report, {}, self.progress.append, "")
            self.ai.configure(dict(self.config, id=self.ai.state["active"], model="changed"))
            self.analyze(report)
            self.ai.configure(dict(self.config, id=self.ai.state["active"], base="http://localhost:20000/v1"))
            self.analyze(report)
            request.assert_not_called()
        self.assertEqual(report, sample_graph())

    def test_inference_whitelist_dedupe_and_no_virtual_nodes(self):
        report = sample_graph()
        def edge(i, j, reason="有共同的频谱方法"):
            return dict(source=i, target=j, reason=reason)
        rows = [edge(1, 1), edge(1, 2), edge(2, 1), edge(1, 3), edge(3, 1), edge(2, 4, " "),
                edge(2, 4, "a" * 161), edge(True, 4), edge(3, 10), edge("n1", "n4"), None, {}]
        response = json.dumps({"edges": rows, "nodes": ["invented"]})
        with patch("thoughtflow.workspace.models.complete", return_value=response) as request:
            self.analyze(report)
        self.assertEqual(report["nodes"], sample_graph()["nodes"])
        self.assertEqual(report["edges"], [*sample_graph()["edges"], dict(edge("n0", "n2"), kind="ai")])
        self.assertNotIn("path", request.call_args.args[3]["notes"][0])
        self.assertFalse(inference.needs_update(report, self.consent))
        self.assertTrue(inference.needs_update(report, ""))
        unchanged = sample_graph()
        with patch("thoughtflow.workspace.models.complete") as request:
            self.analyze(unchanged, report)
            request.assert_not_called()
        self.assertEqual(unchanged, report)
        # An explicit link in either direction supersedes a cached prediction.
        changed = sample_graph()
        changed["edges"].append(dict(source="n2", target="n0", kind="markdown"))
        with patch("thoughtflow.workspace.models.complete", return_value=response):
            self.analyze(changed, report)
        self.assertEqual([e["kind"] for e in changed["edges"]], ["markdown", "markdown"])

    def test_changed_and_removed_endpoints_invalidate_only_affected_edges(self):
        old = sample_graph()
        reply = json.dumps({"edges": [dict(source=1, target=3, reason="理由一"),
                                     dict(source=4, target=5, reason="理由二")]})
        with patch("thoughtflow.workspace.models.complete", return_value=reply):
            self.analyze(old)
        for removed in (False, True):
            current = sample_graph()
            if removed:
                current["nodes"].pop(2)
            else:
                current["nodes"][2].update(rev=100, sha="updated", summary="修改内容")
            with patch("thoughtflow.workspace.models.complete", return_value='{"edges":[]}') as request:
                self.analyze(current, old)
            self.assertEqual(current["edges"][-1]["reason"], "理由二")
            self.assertEqual(len(current["edges"]), 2)
            self.assertEqual(request.call_args.args[3]["focus"], [1] if removed else [1, 3])

    def test_model_failure_or_reconfiguration_keeps_only_markdown(self):
        def switch(*args):
            self.ai.configure(dict(self.config, model="another"))
            return canned(args[3])
        for action in (["invalid"], [Error("模型不可用", 502)], switch):
            report = sample_graph()
            with patch("thoughtflow.workspace.models.complete", side_effect=action):
                with self.assertRaises(Error):
                    self.analyze(report)
            self.assertEqual(report, sample_graph())

    def test_large_graph_uses_bounded_materials_and_resumable_batches(self):
        graph = sample_graph(50_000)
        graph["edges"].append(dict(source="n0", target="n49999", kind="ai", reason="跨学科"))
        refs, overview = materials(graph, [])
        self.assertEqual(overview["overview"]["total"], 50_000)
        self.assertEqual(len(refs), 48)
        self.assertIn("n0", [ref["id"] for ref in refs])
        self.assertEqual(overview["edges"][-1]["reason"], "跨学科")
        graph["edges"].pop()
        with patch("thoughtflow.workspace.models.complete", return_value='{"edges":[]}') as request:
            self.analyze(graph)
        self.assertEqual(request.call_count, 3)
        self.assertTrue(inference.needs_update(graph, self.consent))
        for call in request.call_args_list:
            context = call.args[3]
            self.assertLessEqual(len(context["notes"]), 48)
            self.assertLessEqual(len(context["focus"]), 24)
        self.assertEqual(graph["inference"]["pending"], 50_000 - 72)
        smaller = sample_graph(100)
        with patch("thoughtflow.workspace.models.complete", return_value='{"edges":[]}') as request:
            self.analyze(smaller)
            current = sample_graph(100)
            current["nodes"][-1].update(sha="changed", rev=300)
            self.analyze(current, smaller)
        self.assertFalse(inference.needs_update(current, self.consent))
        self.assertEqual(request.call_args_list[3].args[3]["notes"][0]["title"], "推理方法99")
