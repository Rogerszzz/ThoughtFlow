"""One optional graph projection and a small Beijing-time schedule."""
from datetime import datetime, timedelta
import logging
import re
import threading

from ..store import Error, atomic, check, dumps, uid, now
from . import inference, links
from .mentor import clock
from .sync import document


def due(settings, when):
    if settings["mode"] == "manual":
        return None
    hour, minute = map(int, settings["time"].split(":"))
    planned = when.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if planned <= when:
        planned += timedelta(days=1)
    if settings["mode"] == "weekly":
        planned += timedelta(days=(settings["weekday"] - planned.isoweekday()) % 7)
    return planned.isoformat()


def validate(settings):
    check(settings.get("mode") in ("manual", "daily", "weekly")
          and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", settings.get("time") or "")
          and type(settings.get("weekday")) is int and 1 <= settings["weekday"] <= 7, "图谱刷新时间无效")


class Graph:
    def __init__(self, app):
        self.app = app
        self.ws = app.ws
        self.path = self.ws.store.runtime / "graph-settings.json"
        self.settings = dict(mode="manual", time="03:00", weekday=1, due=None, permission="")
        self.worker = None
        self.running = False
        self.progress = self.result = ""
        self.stale = True
        self.token = uid("graph")
        self.report = {}
        self.stamp = None
        if self.path.is_file():
            try:
                saved = document(self.path)
                validate(saved)
                if saved.get("due"):
                    check(datetime.fromisoformat(saved["due"]).tzinfo, "缺少时区")
                self.settings.update(saved)
                self.result = saved.get("result", "")
            except (Error, OSError, ValueError, TypeError):
                self.result = "图谱配置异常，已暂停自动刷新"

    def permission(self):
        permission = self.settings["permission"]
        return permission if permission and inference.current_permission(self.app) == permission else ""

    def status(self):
        s = self.settings
        return dict(mode=s["mode"], time=s["time"], weekday=s["weekday"], due=s["due"],
                    lastRefresh=s.get("lastRefresh"), ai=bool(self.permission()), running=self.running, progress=self.progress,
                    generated=self.report.get("generated"), result=self.result, stale=self.stale)

    def persist(self, settings):
        atomic(self.path, dumps(settings).encode())
        self.settings = settings

    def configure(self, data):
        check(not self.running, "刷新中，请稍后设置", 409)
        validate(data)
        check(type(data.get("ai")) is bool, "请选择是否启用 AI 关联")
        permission = ""
        if data["ai"]:
            permission = inference.current_permission(self.app)
            check(permission and data.get("consent") is True
                  and data.get("mentorToken") == self.app.mentor.token,
                  "请重新确认模型并授权发送标题及摘要", 409)
        settings = dict(mode=data["mode"], time=data["time"], weekday=data["weekday"],
                        permission=permission, result=self.result, lastRefresh=self.settings.get("lastRefresh"))
        settings["due"] = due(settings, clock())
        self.persist(settings)
        return self.status()

    def file_stamp(self):
        try:
            info = self.ws.snapshot.stat()
            return info.st_size, info.st_mtime_ns, info.st_ino
        except OSError:
            return None

    def load(self):
        try:
            self.report = self.ws.graph()
            self.stamp = self.file_stamp()
        except (Error, OSError, ValueError, KeyError, TypeError, AttributeError):
            try:
                self.install(self.ws.build())
            except Exception:
                self.result = "图谱暂不可用，可稍后刷新"
                logging.warning(self.result)

    def install(self, report, raw=None):
        atomic(self.ws.snapshot, raw or dumps(report).encode())
        self.stamp = self.file_stamp()
        self.report = report
        self.stale = False
        self.token = uid("graph")

    def project(self):
        """Filter stale endpoints after external sync, even before the next graph refresh."""
        nodes = self.ws.notes
        saved = self.report.get("nodes", [])
        self.stale = not self.report or len(saved) != len(nodes) or any(
            n["id"] not in nodes or nodes[n["id"]]["node"]["rev"] != n.get("rev") for n in saved)
        edges = self.report.get("edges", [])
        issues = self.report.get("issues", [])
        if self.stale:
            edges = [e for e in edges if e["source"] in nodes and e["target"] in nodes]
            issues = [i for i in issues if i.get("source") in nodes]
        if edges != self.app.data["edges"] or issues != self.app.data["issues"]:
            self.token = uid("graph")
        self.app.data = dict(self.app.data, edges=edges, issues=issues)

    def tick(self, when=None):
        with self.app.lock:
            upcoming = self.settings.get("due")
            if not upcoming or self.running or self.app.synced is None:
                return
            when = when or clock()
            if when >= datetime.fromisoformat(upcoming):
                self.persist(dict(self.settings, due=due(self.settings, when)))
                self.start()

    def start(self):
        check(self.app.synced is not None, "请先同步目录", 409)
        if not self.running:
            self.running = True
            self.progress = "正在同步目录"
            self.worker = threading.Thread(target=self.run, name="workspace-graph", daemon=False)
            self.worker.start()
        return self.status()

    def refresh(self):
        app, ws = self.app, self.ws
        with ws.prepare(write_ids=False) as batch, app.lock:
            summary = ws.publish(batch)
            if summary["changed"] or summary["removed"] or ws.errors != app.errors or app.last_error:
                app._publish()
            previous = self.report
            permission = self.permission()
            unchanged = not self.stale and self.file_stamp() == self.stamp and self.stamp is not None
            generation = ws.generation
            if unchanged and not inference.needs_update(previous, permission):
                return "已同步，图谱无变化"
            self.progress = "正在解析引用"
            notes, current, history = ws.notes.copy(), ws.current, ws.history
        if unchanged:
            report = dict(previous, edges=[e for e in previous["edges"] if e["kind"] == "markdown"])
            report.pop("inference", None)
        else:
            report = dict(links.graph(notes, current, history), vault=ws.store.id, schema=2)
        check(ws.generation == generation, "笔记已更新，请再次刷新")
        try:
            message = inference.enrich(app, report, previous, lambda msg: setattr(self, "progress", msg), permission)
        except Exception:
            logging.warning("AI 关联不可用，本次仅生成原文引用")
            message = "AI 关联失败，仅生成 Markdown 关系"
        report["generated"] = now()
        self.progress = "正在保存图谱"
        raw = dumps(report).encode()
        with app.lock:
            check(ws.generation == generation, "笔记已更新，请再次刷新")
            self.install(report, raw)
            self.project()
        return f"已刷新 {len(notes)} 篇 · {message}"

    def run(self):
        try:
            result = self.refresh()
        except Exception as exc:
            logging.warning("图谱刷新失败", exc_info=True)
            result = "刷新失败，保留上次图谱 · " + str(exc)[:160]
        with self.app.lock:
            self.result, self.running, self.progress = result, False, ""
            try:
                self.persist(dict(self.settings, result=result, lastRefresh=now()))
            except OSError:
                self.result += " · 无法记录状态"
