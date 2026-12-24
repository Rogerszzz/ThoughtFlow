"""Optional Linux smoke test. Real Git, builds, HTTP and CLI, isolated systemctl substitute."""
from contextlib import contextmanager
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import secrets
import shlex
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
SERVICE = "thoughtflow.service"
TIMER = "thoughtflow-backup.timer"


class Manager:
    def __init__(self, env, tmp):
        self.env = env
        self.units = Path(env["XDG_CONFIG_HOME"]) / "systemd/user"
        self.log = tmp / "process.log"
        self.child = None
        self.enabled = set()
        self.fail_once = False

    def active(self):
        return self.child is not None and self.child.poll() is None

    def close(self):
        if self.active():
            self.child.send_signal(signal.SIGINT)
            self.child.wait(timeout=10)

    def execute(self, user, op, *args):
        assert user == "--user"
        if op == "daemon-reload":
            return ""
        name = next(a for a in args if not a.startswith("--"))
        path = self.units / name
        if op == "show":
            if not path.is_file():
                return "LoadState=not-found\nActiveState=inactive"
            running = self.active() if name == SERVICE else name in self.enabled
            pid = self.child.pid if name == SERVICE and running else 0
            return (f"LoadState=loaded\nFragmentPath={path}\nDropInPaths=\nMainPID={pid}\n"
                    f"ActiveState={'active' if running else 'inactive'}")
        if op == "enable":
            self.enabled.add(name)
        elif op == "disable":
            self.enabled.discard(name)
        elif op == "stop" and name == SERVICE:
            self.close()
        elif op == "start" and name == SERVICE:
            if not self.active():
                if self.fail_once:
                    self.fail_once = False
                    return ""  # systemd accepted start, but the new process immediately exited
                unit = dict(line.split("=", 1) for line in path.read_text().splitlines() if "=" in line)
                cmd = shlex.split(unit["ExecStart"].replace("%%", "%").replace("$$", "$"))
                with self.log.open("ab") as log:
                    self.child = subprocess.Popen(cmd, cwd=unit["WorkingDirectory"].replace("%%", "%"),
                                                  env=self.env, stdout=log, stderr=log)
        else:
            raise AssertionError((op, args))
        return ""


@contextmanager
def isolated(tmp):
    tool = tmp / "bin"
    tool.mkdir()
    token = secrets.token_urlsafe(32)
    fake = tool / "systemctl"
    fake.write_text("""#!/usr/bin/env python3
import json, os, socket, sys
with socket.socket() as sock:
    sock.connect(('127.0.0.1', int(os.environ['TEST_CONTROL'])))
    sock.sendall((json.dumps([os.environ["TEST_AUTH"], sys.argv[1:]]) + chr(10)).encode())
    ok, message = json.loads(sock.makefile('rb').readline())
    print(message, file=sys.stdout if ok else sys.stderr)
    sys.exit(0 if ok else 1)
""")
    fake.chmod(0o700)
    (tmp / "run").mkdir(mode=0o700)
    home = tmp / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "THOUGHTFLOW_", "XDG_"))}
    env.update(PATH=str(tool) + os.pathsep + env["PATH"], HOME=str(home), PYTHON=sys.executable,
               TEST_AUTH=token, XDG_CONFIG_HOME=str(home / ".config"), XDG_RUNTIME_DIR=str(tmp / "run"),
               DBUS_SESSION_BUS_ADDRESS="unix:path=" + str(tmp / "no-bus"), GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Local test", GIT_COMMITTER_NAME="Local test",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid",
               PIP_DISABLE_PIP_VERSION_CHECK="1")
    mgr = Manager(env, tmp)

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                self.request.settimeout(3)
                key, args = json.loads(self.rfile.readline(4096))
                if key != token:
                    raise PermissionError()
                value = [True, mgr.execute(*args)]
            except Exception as exc:
                value = [False, repr(exc)]
            self.wfile.write((json.dumps(value) + "\n").encode())

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as server:
        env["TEST_CONTROL"] = str(server.server_address[1])
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield mgr
        finally:
            server.shutdown()
            thread.join()
            mgr.close()


def exercise(tmp, mgr):
    src, origin = tmp / "checkout", tmp / "origin"
    data, backups, app = tmp / "个人 笔记", tmp / "备份", tmp / "releases home"
    config = tmp / "服务 配置"
    src.mkdir()

    def run(*args, cwd=src, fails=False):
        proc = subprocess.run(args, cwd=cwd, env=mgr.env, capture_output=True, text=True, timeout=300)
        if bool(proc.returncode) != fails:
            log = mgr.log.read_text()[-1200:] if mgr.log.exists() else ""
            raise AssertionError((args, proc.stdout[-1000:], proc.stderr[-1500:], log))
        if str(args[0]).startswith("./"):
            print(args[0], "expected failure" if fails else "OK", flush=True)
        return proc.stdout + proc.stderr

    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().strip("\0")
    for name in paths.split("\0"):
        (src / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(ROOT / name, src / name)
    run("git", "init", "-b", "develop/0.2")
    run("git", "add", ".")
    run("git", "commit", "-m", "first")
    first = run("git", "rev-parse", "HEAD").strip()
    run("git", "clone", "--quiet", str(src), str(origin))
    run("git", "remote", "add", "origin", str(origin))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    install = ("./install.sh", "--install-dir", app, "--data-dir", data, "--backup-dir", backups,
               "--config-dir", config, "--port", str(port))
    run(*install)
    assert mgr.active() and SERVICE in mgr.enabled
    assert (config / "instance.json").is_file()
    assert not (Path(mgr.env["XDG_CONFIG_HOME"]) / "thoughtflow").exists()
    assert str(config) in run("./status.sh") and str(config) in run("./status.sh", "--config-dir", config)
    run("./status.sh", "--config-dir", tmp / "not-installed", fails=True)
    assert not (tmp / "not-installed").exists()
    pid = mgr.child.pid
    run(*install)
    assert mgr.child.pid == pid

    model_keys = {name: secrets.token_urlsafe(24) for name in ("model-a", "model-b")}

    def no_keys(content):
        assert all(key.encode() not in content for key in model_keys.values())

    def post(path, payload, token=None):
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            headers = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"}
            if token:
                headers["Authorization"] = "Bearer " + token
            else:
                headers["X-ThoughtFlow"] = "local"
            conn.request("POST", path, json.dumps(payload), headers)
            response = conn.getresponse()
            assert response.status == 200
            raw = response.read()
            no_keys(raw)
            return json.loads(raw)
        finally:
            conn.close()

    token = post("/v2/access/issue", dict(name="演练", scopes=["notes", "submit"]))["token"]
    credential = config / "tunnel.token"
    credential.write_text(token)
    credential.chmod(0o600)
    assert "search_notes" in run("./examples/tunnel-stdio.sh", "--check")
    assert "search_notes" in run("./examples/tunnel-stdio.sh", "--check", "--token-file", credential,
                                 "--port", str(port), "--config-dir", config)
    message = dict(jsonrpc="2.0", id=1, method="tools/call", params=dict(
        name="propose_note", arguments=dict(path="接入演练.md", content="等待人工确认", reason="验证升级")))
    draft = post("/mcp", message, token)["result"]["structuredContent"]["draft_id"]
    run("./install.sh", "--port", "18000" if port != 18000 else "18001", fails=True)
    run("./rollback.sh", fails=True)
    # Seed snapshots in the layout of the first 0.2 service release, before receipts.
    initial, = backups.glob("*-install-*")
    def prior(name):
        saved = backups / f"{name}-{first[:12]}"
        shutil.copytree(initial, saved)
        (saved / ".thoughtflow-backup.json").unlink()
        return saved
    manual = prior("20010101T000000.000000Z-manual")
    aged = prior("20010102T000000.000000Z-daily")
    latest = prior("20010103T000000.000000Z-daily")
    assert str(aged) in run("./cleanup.sh") and aged.is_dir()
    run("./cleanup.sh", "--apply")
    assert not aged.exists() and latest.is_dir() and mgr.child.pid == pid
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        upstream = s.getsockname()[1]
    run("./stop.sh")
    run(sys.executable, "scripts/remote_mcp.py", "configure", "--root", data, "--port", str(upstream),
        "--origin", "https://mcp.example.com", "--redirect-uri", "http://127.0.0.1:35432/callback")
    run("./start.sh", "--config-dir", config)
    assert post("/v2/remote/status", {})["enabled"]
    remote_token = post("/v2/access/issue", dict(name="外部演练", scopes=["notes"], remote=True))["token"]

    def check_remote():
        conn = HTTPConnection("127.0.0.1", upstream, timeout=5)
        headers = {"Content-Type": "application/json", "Authorization": "Bearer " + remote_token,
                   "Host": "mcp.example.com", "X-Forwarded-Proto": "https"}
        try:
            conn.request("POST", "/mcp", json.dumps(dict(jsonrpc="2.0", method="tools/list", id=1)), headers)
            reply = conn.getresponse()
            assert reply.status == 200 and len(json.load(reply)["result"]["tools"]) == 5
        finally:
            conn.close()

    check_remote()
    # Two profiles can use the same provider without sharing a credential.
    for name, key in model_keys.items():
        post("/v2/ai/config", dict(action="save", name=name, model=name, key=key,
                                   base="http://127.0.0.1:17841/v1", token=post("/v2/state", {})["mentorToken"]))

    def check_models():
        profiles = post("/v2/state", {})["mentor"]["profiles"]
        assert len(profiles) == 2 and {p["model"] for p in profiles} == set(model_keys)
        assert all(p["hasKey"] and p["credentialSource"] == "stored" for p in profiles)
        store = config / "secrets.json"
        assert store.stat().st_mode & 0o777 == 0o600
        raw = store.read_bytes()
        assert all(key.encode() in raw for key in model_keys.values())
        assert not (Path(mgr.env["XDG_CONFIG_HOME"]) / "thoughtflow/secrets.json").exists()

    check_models()
    state = post("/v2/backup/status", {})
    assert state["managed"] and state["daily"] is None and state["days"] == 7
    originals = set(backups.iterdir())
    policy = dict(days=12, weeks=5, months=8, daily="02:15")
    post("/v2/backup/settings", policy)
    assert TIMER in mgr.enabled and "02:15:00 Asia/Shanghai" in (mgr.units / TIMER).read_text()
    post("/v2/backup/settings", dict(policy, daily=None))
    assert TIMER not in mgr.enabled and set(backups.iterdir()) == originals
    run("./backup.sh", "--daily", "03:30")
    assert TIMER in mgr.enabled and "近 12 天 / 5 周 / 8 月" in run("./status.sh")
    assert post("/v2/backup/status", {})["daily"] == "03:30"
    if shutil.which("systemd-analyze"):
        run("systemd-analyze", "--user", "verify", "--man=no", *mgr.units.glob("thoughtflow*"))
        print("systemd unit syntax OK", flush=True)
    job = mgr.units / "thoughtflow-backup.service"
    job_config = dict(line.split("=", 1) for line in job.read_text().splitlines() if "=" in line)
    pid = mgr.child.pid
    result = run(*shlex.split(job_config["ExecStart"]), cwd=job_config["WorkingDirectory"])
    assert "已删除" in result and not latest.exists() and manual.is_dir() and initial.is_dir()
    assert mgr.active() and len(list(backups.glob("*-daily-*"))) == 1
    assert mgr.child.pid != pid and post("/v2/backup/status", {})["daily"] == "03:30"
    check_models()
    daily, = backups.glob("*-daily-*")
    assert len(json.loads((daily / "runtime/mentor.json").read_bytes())["profiles"]) == 2
    assert (daily / "runtime/reviews.sqlite").is_file()
    assert not (daily / "runtime/mcp-access.json").exists()
    assert not (daily / "runtime/remote-oauth.sqlite").exists()
    assert not (daily / "runtime/remote-mcp.json").exists()
    run("./backup.sh", "--disable-daily")
    assert TIMER not in mgr.enabled
    note = data / "knowledge/实验记录.md"
    note.write_text("before\n", encoding="utf8")
    run("./backup.sh")
    assert mgr.active() and "nt_" in note.read_text()
    assert any((p / "knowledge" / note.name).exists() for p in backups.iterdir())
    run("./upgrade.sh")
    assert (app / "current").resolve().name == first
    (origin / "README.md").write_text("second version\n")
    run("git", "commit", "-am", "second", cwd=origin)
    second = run("git", "rev-parse", "HEAD", cwd=origin).strip()
    mgr.fail_once = True
    result = run("./upgrade.sh", fails=True)
    assert "健康检查失败" in result and mgr.active() and not (app / "previous").exists()
    assert (app / "current").resolve().name == first and not (app / ".switch.json").exists()
    check_models()
    run("./upgrade.sh")
    assert second in run("./status.sh") and mgr.active()
    assert (app / "current").resolve().name == second
    check_models()
    assert run("git", "rev-parse", "HEAD").strip() == first
    after = note.read_bytes() + b"after upgrade\n"
    note.write_bytes(after)
    run("./rollback.sh")
    assert note.read_bytes() == after and mgr.active() and (app / "current").resolve().name == first
    check_models()
    run("./stop.sh")
    run("./backup.sh")
    assert not mgr.active()
    snapshots = set(backups.iterdir())
    run("./upgrade.sh", "--commit", second, "--no-backup")
    assert snapshots == set(backups.iterdir())
    assert not mgr.active() and (app / "current").resolve().name == second
    run("./start.sh")
    assert mgr.active() and note.read_bytes() == after
    check_models()
    check_remote()
    assert post("/v2/backup/status", {})["days"] == 12
    assert post("/v2/review/detail", dict(id=draft))["state"] == "pending"
    assert post("/mcp", message, token)["result"]["structuredContent"]["draft_id"] == draft
    assert not (data / "knowledge/接入演练.md").exists()
    run("./stop.sh")
    assert manual.is_dir() and initial.is_dir()
    for folder in (data, backups):
        for path in folder.rglob("*"):
            assert path.name != "secrets.json"
            if path.is_file():
                no_keys(path.read_bytes())
    no_keys(mgr.log.read_bytes())
    assert not (src / "secrets.json").exists()
    run("git", "check-ignore", "secrets.json")
    print("PASS install, retention, timer, backups, upgrade, failed health, recovery, rollback, model keys and MCP",
          flush=True)


if __name__ == "__main__":
    if sys.platform != "linux" or not __debug__:
        sys.exit("请使用 Linux 和未开启 -O 的 Python")
    with tempfile.TemporaryDirectory(prefix="tf-service-") as folder:
        with isolated(Path(folder)) as manager:
            exercise(Path(folder), manager)
