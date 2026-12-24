"""Run a disposable local benchmark. See docs/PERFORMANCE.md for the protocol."""
import argparse
import json
import multiprocessing
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import threading
import time


PROJECT = Path(__file__).resolve().parents[1]
CLOCK = time.perf_counter


def note_id(index):
    return f"nt_{index:032x}"


def seed(root, count):
    from thoughtflow.workspace.sync import initialize

    initialize(root)
    for i in range(count):
        folder = root / "knowledge" / f"目录{i // 500:03}"
        if i % 500 == 0:
            folder.mkdir()
        link = f"\n参见 [[笔记{i - 1:06}]]。\n" if i % 5 == 4 else ""
        raw = (f"---\nid: {note_id(i)}\n---\n# 笔记{i:06}\n\n"
               f"运动控制的频率响应，测量样本 sample{i:06}。\n{link}")
        (folder / f"笔记{i:06}.md").write_bytes(raw.encode())


def measure(label, operation, repeats=1):
    samples = []
    for i in range(repeats):
        start = CLOCK()
        result = operation(i)
        samples.append((CLOCK() - start) * 1000)
    report(**{label + "_ms": round(median(samples), 3)})
    return result


def report(**data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def idle_and_browser(server, count):
    runner = threading.Thread(target=server.serve_forever, args=(0.25,))
    runner.start()
    try:
        start = CLOCK()
        cpu = time.process_time()
        time.sleep(10)
        percent = 100 * (time.process_time() - cpu) / (CLOCK() - start)
        status = Path("/proc/self/status").read_text()
        rss = int(status.split("VmRSS:")[1].split()[0]) / 1024
        report(idle_cpu_pct=round(percent, 2), rss_mib=round(rss, 2))
        subprocess.run(["node", PROJECT / "workspace-ui/test/benchmark.mjs",
                        f"http://{server.host}/", str(count)], check=True, timeout=180)
    finally:
        server.shutdown()
        runner.join()


def operations(app, count):
    target = count // 2
    note = measure("read", lambda i: app.call("read", {"id": note_id(target + i)}), 5)
    assert note["id"] == note_id(target + 4)
    hits = measure("search", lambda i: app.call("search", {"text": f"sample{target + i:06}"}), 5)
    assert len(hits) == 1 and hits[0]["id"] == note["id"]
    hits = measure("common_search", lambda _: app.call("search", {"text": "频率响应"}), 3)
    assert len(hits) == min(count, 60)

    previous = note

    def save(i):
        nonlocal previous
        body = note["body"] + f"\n修订 {i}\n"
        result = app.call("save", {"id": note["id"], "base": previous["rev"], "body": body})
        assert result["rev"] != previous["rev"] and result["body"] == body
        previous = result
        return result

    saved = measure("save", save, 3)
    path = app.ws.folder / saved["path"]
    with path.open("ab") as stream:
        stream.write("\n[[笔记000000]]\n".encode())
    if "graphStatus" in app.call("state", {}):
        def refresh(_):
            status = app.call("graph/start", {})
            start = CLOCK()
            while status["running"]:
                if CLOCK() - start > 600:
                    raise TimeoutError("graph refresh")
                time.sleep(0.01)
                status = app.call("graph/status", {})
            return status

        status = measure("graph", refresh)
        assert not status["stale"] and status["generated"] is not None, status
    else:
        measure("graph", lambda _: app.call("refresh", {}))
    assert len(app.data["edges"]) == count // 5 + 1 and len(app.data["nodes"]) == count
    updated = app.call("read", {"id": saved["id"]})
    assert updated["rev"] != saved["rev"] and "[[笔记000000]]" in updated["body"]


def trial(root, count, phase):
    from thoughtflow.server import owner
    from thoughtflow.workspace.sync import Workspace
    from thoughtflow.workspace.web import make_server

    start = CLOCK()
    workspace = Workspace(root)
    with owner(workspace.store), make_server(workspace, 0) as server:
        elapsed = (CLOCK() - start) * 1000
        if server.app.last_error:
            raise RuntimeError(server.app.last_error)
        report(**{phase + "_ms": round(elapsed, 3)})
        assert len(server.app.data["nodes"]) == count
        assert len(server.app.data["edges"]) == count // 5
        if phase == "restart":
            idle_and_browser(server, count)
            operations(server.app, count)


def run(project, root, count):
    report(notes=count, project=str(project))
    source = root / "source"
    seed(source, count)
    for phase in ("first", "restart"):
        proc = multiprocessing.get_context("spawn").Process(target=trial, args=(source, count, phase))
        proc.start()
        proc.join()
        if proc.exitcode:
            raise RuntimeError(f"trial failed with exit code {proc.exitcode}")

    for label in ("backup", "restore"):
        destination = root / label
        result = measure(label, lambda _: subprocess.check_output(
            [sys.executable, project / "scripts/copy_workspace.py", source, destination]))
        copied = json.loads(result)
        assert copied["notes"] == count
        source = destination
    report(verified_notes=copied["notes"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=PROJECT, help="checkout with UI already built")
    parser.add_argument("--sizes", nargs="+", type=int, default=[5000, 50000])
    args = parser.parse_args()
    project = args.project.resolve()
    sys.path.insert(0, str(project))
    os.environ.pop("THOUGHTFLOW_API_KEY", None)
    os.environ.pop("THOUGHTFLOW_BASE_URL", None)
    for size in args.sizes:
        if size < 10:
            parser.error("use at least 10 notes")
        with tempfile.TemporaryDirectory(prefix="thoughtflow-benchmark-") as tmp:
            run(project, Path(tmp), size)
