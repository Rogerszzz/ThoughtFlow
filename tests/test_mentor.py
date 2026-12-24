import json
from datetime import datetime, timedelta
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from examples.demo_model import Handler, ThreadingHTTPServer
from thoughtflow.store import Error
from thoughtflow.workspace.examples import create_demo
from thoughtflow.workspace.mentor import Mentor, ZONE, next_run, parse_topics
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
        self.app._scan(None)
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
        self.assertEqual(self.ws.scan()["revisions"], 0)

    def test_local_transport_and_in_memory_secrets(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            worker = threading.Thread(target=server.serve_forever, args=(0.02,))
            worker.start()
            try:
                self.configure(base=f"http://127.0.0.1:{server.server_port}/v1", key="test-key-only")
                result = self.call("ask", id=self.note["id"], rev=1, excerpt=self.note["body"][:20],
                                   question="举例", history=[dict(question="为什么", answer="举例说明")])
                self.assertIn("1 轮", result["answer"])
                self.call("run")
                self.ai.worker.join(3)
            finally:
                server.shutdown()
                worker.join()
        self.assertNotIn("test-key-only", json.dumps(self.app.call("state", {})))
        self.assertNotIn("test-key-only", self.ai.path.read_text(encoding="utf8"))
        restarted = Mentor(self.app)
        self.assertEqual(restarted.state["history"][0]["status"], "done")
        self.assertEqual(len(restarted.state["history"][0]["topics"][0]["refs"]), 1)
        with self.assertRaisesRegex(Error, "密钥"):
            restarted.connection()
        self.assertEqual(self.ws.store.verify()["revisions"], 19)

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
            for rev, excerpt in ((1, "不存在的选择"), (7, self.note["body"])):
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
                self.call("ask", id=self.note["id"], rev=1, excerpt=self.note["body"], question="解释")
            except Error as exc:
                errors.append(exc.status)
        with patch("thoughtflow.workspace.models.complete", side_effect=slow):
            worker = threading.Thread(target=ask)
            worker.start()
            self.assertTrue(started.wait(2))
            self.app.call("save", dict(id=self.note["id"], base=1, body="已更新"))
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
            self.assertEqual(len(request.call_args.args[3]["notes"]), 12)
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
