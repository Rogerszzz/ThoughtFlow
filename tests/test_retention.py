"""Retention policy and deletion boundaries. Only temporary, synthetic data."""
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timedelta, timezone
from io import StringIO
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from scripts import manage, releases as rel, retention as policy
from scripts.copy_workspace import copy_workspace
from thoughtflow.server import owner
from thoughtflow.workspace.sync import Workspace, initialize


NOW = datetime(2027, 1, 5, 12, tzinfo=policy.BEIJING)


def daily(when):
    return policy.Entry(Path(when.isoformat()), "daily", when, ())


class CalendarTests(unittest.TestCase):
    def test_calendar_union_across_new_year(self):
        entries = [daily(NOW - timedelta(days=i)) for i in range(240)]
        reasons = policy.keep_reasons(entries, NOW, None, None)
        kept = {e.when.strftime("%Y-%m-%d") for e in entries if e.path in reasons}
        self.assertEqual(kept, {
            "2027-01-05", "2027-01-04", "2027-01-03", "2027-01-02", "2027-01-01",
            "2026-12-31", "2026-12-30", "2026-12-27", "2026-12-20", "2026-11-30",
            "2026-10-31", "2026-09-30", "2026-08-31"})
        self.assertEqual(reasons[entries[0].path], "日/周/月保留点")
        self.assertEqual(reasons[entries[2].path], "日/周保留点")
        self.assertEqual(reasons[entries[5].path], "日/月保留点")

    def test_beijing_midnight_newest_in_bucket(self):
        now = datetime(2026, 12, 31, 17, tzinfo=timezone.utc)
        items = [daily(now - timedelta(minutes=i)) for i in (15, 59, 60, 61, 65)]
        reasons = policy.keep_reasons(items, now, None, None)
        self.assertEqual(set(reasons), {items[0].path, items[3].path})

    def test_long_gap_guards_latest_and_future(self):
        old = daily(NOW - timedelta(days=900))
        newer = daily(NOW - timedelta(days=730))
        future = daily(NOW + timedelta(days=1))
        selected = policy.keep_reasons([old, future, newer], NOW, None, None)
        self.assertEqual(set(selected), {newer.path, future.path})


@unittest.skipUnless(sys.platform == "linux", "Linux service only")
class RetentionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.live = self.root / "live"
        initialize(self.live)
        self.ws = Workspace(self.live)
        self.note = self.ws.folder / "笔记.md"
        self.note.write_text("我的笔记\n", encoding="utf8")
        self.ws.scan()
        self.original = self.note.read_bytes()
        self.vault = self.ws.store.id
        self.app = self.root / "app"
        self.copies = self.root / "backups"
        self.copies.mkdir()
        self.releases = self.app / "releases"
        info = dict(source=str(self.root / "src"), app=str(self.app), data=str(self.live),
                    backups=str(self.copies), vault=self.vault, port=17839, daily=None)
        self.inst = manage.Installation(self.root / "cfg", info)
        self.inst.service = MagicMock()
        self.inst.service.running.return_value = False
        rel.save(self.app / ".managed.json", info)
        self.versions = [self.release(i) for i in range(5)]
        rel.point(self.app, "current", self.versions[0])
        rel.point(self.app, "previous", self.versions[1])
        self.out = StringIO()
        self.enterContext(redirect_stdout(self.out))
        self.enterContext(redirect_stderr(self.out))

    def tearDown(self):
        self.assertEqual(self.note.read_bytes(), self.original)
        self.assertEqual(self.live.resolve(), self.inst.data)
        self.assertTrue(self.ws.search("我的笔记"))

    def release(self, number):
        path = self.releases / f"{number:040x}"
        for f in (rel.python(path), path / "workspace-ui/dist/index.html"):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.touch()
        marker = path / rel.STAMP
        rel.save(marker, dict(schema=rel.SCHEMA, version="0.2.0-dev", commit=path.name))
        t = 1_600_000_000 + number
        os.utime(marker, (t, t))
        return path

    def backup(self, days, kind="daily", *, legacy=False):
        stamp = (NOW - timedelta(days=days)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        commit = "f" * 40
        path = self.copies / f"{stamp}-{kind}-{commit[:12]}"
        copy_workspace(self.live, path)
        if not legacy:
            rel.save(path / policy.STAMP, policy.receipt(path, kind, commit, self.vault))
        return path

    def clean(self, apply=True):
        return policy.cleanup(self.inst, apply=apply, now=NOW)

    def test_three_releases_pins_rollback_and_current(self):
        self.assertEqual(self.clean(), 2)
        self.assertEqual(set(self.releases.iterdir()), {self.versions[i] for i in (0, 1, 4)})
        self.assertEqual(self.inst.current(), self.versions[0])
        self.assertEqual(rel.linked(self.app, "previous"), self.versions[1])
        self.assertEqual(self.clean(), 0)

    def test_independent_upgrade_rollback_and_permanent_copies(self):
        important = [self.backup(730, purpose) for purpose in ("manual", "install")]
        sets = [[self.backup(i, purpose, legacy=i == 4) for i in range(5)]
                for purpose in ("upgrade", "rollback")]
        self.clean()
        self.assertEqual(set(self.copies.iterdir()), {*important, *sets[0][:3], *sets[1][:3]})

    def test_configured_retention_windows(self):
        newest, older, archive = self.backup(0), self.backup(1), self.backup(120)
        pinned = self.backup(900, "manual")
        self.inst.info["retention"] = dict(days=1, weeks=1, months=False)
        with self.assertRaises(RuntimeError):
            self.clean()
        self.assertTrue(all(p.exists() for p in (newest, older, archive, pinned)))
        self.inst.info["retention"] = dict(days=1, weeks=1, months=1)
        self.clean()
        self.assertIn("近 1 天 / 1 周 / 1 月", self.out.getvalue())
        self.assertEqual(set(self.copies.iterdir()), {newest, pinned})

    def test_preview_matches_apply_without_writes(self):
        fresh = self.backup(0)
        stale = self.backup(240)
        before = {p: p.lstat().st_mtime_ns for p in self.root.rglob("*")}
        self.assertEqual(self.clean(False), 3)
        self.assertIn(f"拟删除 {stale}", self.out.getvalue())
        self.assertEqual(before, {p: p.lstat().st_mtime_ns for p in self.root.rglob("*")})
        self.assertEqual(self.clean(), 3)
        self.assertTrue(fresh.exists())
        self.assertFalse(stale.exists())
        self.inst.service.start.assert_not_called()
        self.inst.service.stop.assert_not_called()

    def test_foreign_modified_busy_and_unrecognized_are_skipped(self):
        self.backup(0)
        foreign = self.backup(220)
        rel.save(foreign / rel.MARKER, {"schema": rel.SCHEMA, "vault": "foreign"})
        malformed = self.backup(221)
        (malformed / policy.STAMP).write_bytes(b"{")
        modified = self.backup(222)
        (modified / "runtime/workspace-graph.json").touch()
        busy = self.backup(223)
        extra = self.backup(224)
        (extra / "personal.txt").touch()
        renamed = self.backup(225, "manual")
        renamed.rename(renamed.with_name(renamed.name.replace("manual", "daily")))
        (self.copies / "unknown").mkdir()
        (self.copies / "20250201T000000.000000Z-daily-abcdef012345").symlink_to(self.live)
        (self.releases / ("b" * 40)).symlink_to(self.versions[0])
        (self.releases / ("a" * 40)).mkdir()
        before = set(self.copies.iterdir())
        with owner(Workspace(busy).store):
            self.clean()
        self.assertEqual(set(self.copies.iterdir()), before)
        self.assertTrue((self.releases / ("b" * 40)).is_symlink())
        self.assertTrue((self.releases / ("a" * 40)).is_dir())
        self.assertIn("占用中", self.out.getvalue())

    def test_guard_blocks_journal_unhealthy_and_mismatched_roots(self):
        self.inst.journal.touch()
        with self.assertRaises(RuntimeError):
            self.clean()
        self.inst.journal.unlink()
        self.inst.service.running.return_value = True
        self.inst.service.healthy.return_value = False
        with self.assertRaises(RuntimeError):
            self.clean()
        self.inst.service.running.return_value = False
        rel.save(self.app / ".managed.json", dict(self.inst.info, backups="/tmp/other"))
        with self.assertRaises(RuntimeError):
            self.clean()
        self.assertTrue(all(d.is_dir() for d in self.versions))

    def test_mounted_and_replaced_directories_survive(self):
        self.backup(0)
        mounted = self.backup(250)
        with patch.object(policy, "mounts", return_value={mounted / "knowledge/something"}):
            self.clean()
        self.assertTrue(mounted.exists())
        item = policy.inspect_backup(mounted, self.vault)
        pins = policy.guard(self.inst)
        mounted.rename(self.root / "other")
        mounted.symlink_to(self.live)
        with self.assertRaises(RuntimeError):
            policy.remove(self.inst, item, pins)
        self.assertTrue(mounted.is_symlink())

    def test_only_successful_maintenance_runs_cleanup(self):
        self.inst.service.running.return_value = True
        with patch.object(self.inst, "snapshot"), patch.object(rel, "probe", side_effect=RuntimeError), \
                patch.object(policy, "cleanup") as clean:
            with self.assertRaises(RuntimeError):
                self.inst.maintain("upgrade", self.versions[3])
            clean.assert_not_called()
        with patch.object(self.inst, "snapshot"), patch.object(rel, "probe"), \
                patch.object(policy, "cleanup", side_effect=OSError("no space")) as clean:
            self.inst.maintain("upgrade", self.versions[3])
            clean.assert_called_once_with(self.inst, apply=True, automatic=True)
            self.assertEqual(self.inst.current(), self.versions[3])
            self.assertIn("自动清理未完成", self.out.getvalue())
            self.assertFalse(self.inst.journal.exists())

    def test_automatic_prune_after_backup_and_noop_upgrade(self):
        versions = set(self.versions)
        self.inst.maintain("upgrade", self.inst.current())
        self.assertEqual(set(self.releases.iterdir()), versions)
        with patch.object(rel, "copy", side_effect=lambda _, src, dest: copy_workspace(src, dest)):
            self.inst.maintain("manual")
        self.assertEqual(len(list(self.releases.iterdir())), 3)
        saved, = self.copies.iterdir()
        self.assertEqual(policy.inspect_backup(saved, self.vault).kind, "manual")
