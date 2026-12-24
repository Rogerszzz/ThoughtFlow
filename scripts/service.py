"""Ubuntu user service and timer. No system unit or proxy configuration."""
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

SERVICE = "thoughtflow.service"
LEGACY_SERVICE = "thoughtflow-02.service"
MARK = "# Managed by ThoughtFlow 0.2\n"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf8", delete=False)
    try:
        with temp as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def systemctl(*args):
    command = ["systemctl", "--user", *args]
    result = subprocess.run(command, capture_output=True, text=True, timeout=130)
    missing = args[0] == "show" and "LoadState=not-found" in result.stdout.splitlines()
    require(result.returncode == 0 or missing, result.stderr.strip() or f"用户服务命令失败 · {args[0]}")
    return result.stdout.strip()


def spec(path):
    return str(path).replace("%", "%%")


def argument(path):
    return '"' + spec(path).replace("$", "$$").replace('"', '\\"') + '"'


def config_root():
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    require(root.is_absolute(), "XDG_CONFIG_HOME 必须是绝对路径")
    return root.resolve()


def unit_config(name):
    """Find a custom config directory without a second registry or a running service."""
    unit = config_root() / "systemd/user" / name
    if unit.is_symlink() or not unit.is_file():
        return None
    text = unit.read_text(encoding="utf8")
    if not text.startswith(MARK):
        return None
    match = re.search(r"^EnvironmentFile=-(.+)/model[.]env$", text, re.MULTILINE)
    require(match and match[1].startswith("/"), f"无法确定服务的配置目录 · {name}")
    return Path(match[1].replace("%%", "%"))


@dataclass
class Service:
    config: Path
    app: Path
    data: Path
    port: int
    name: str = SERVICE

    @property
    def job(self):
        return self.name.removesuffix(".service") + "-backup.service"

    @property
    def timer(self):
        return self.name.removesuffix(".service") + "-backup.timer"

    @property
    def units(self):
        return config_root() / "systemd/user"

    def service_text(self):
        return MARK + f"""[Unit]
Description=ThoughtFlow 0.2 personal workspace
After=network.target

[Service]
Type=exec
WorkingDirectory={spec(self.app / 'current')}
EnvironmentFile=-{spec(self.config / 'model.env')}
ExecStart=/usr/bin/env .venv-02/bin/python -m thoughtflow --root {argument(self.data)} workspace serve --port {self.port} --no-browser
Restart=on-failure
RestartSec=5
KillSignal=SIGINT
TimeoutStopSec=90
UMask=0077
NoNewPrivileges=true

[Install]
WantedBy=default.target
"""

    def backup_text(self):
        return MARK + f"""[Unit]
Description=ThoughtFlow 0.2 offline backup

[Service]
Type=oneshot
WorkingDirectory={spec(self.app / 'current')}
ExecStart=/usr/bin/env .venv-02/bin/python scripts/manage.py backup --scheduled
TimeoutStartSec=infinity
UMask=0077
NoNewPrivileges=true
"""

    def timer_text(self, at):
        require(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", at), "备份时间应为 HH:MM")
        return MARK + f"""[Unit]
Description=ThoughtFlow 0.2 daily backup

[Timer]
OnCalendar=*-*-* {at}:00 Asia/Shanghai
Persistent=true
AccuracySec=1min
Unit={self.job}

[Install]
WantedBy=timers.target
"""

    def inspect(self, unit=None, *, allow_missing=False, expected=None):
        unit = unit or self.name
        fields = systemctl("show", unit, "--property=LoadState,ActiveState,FragmentPath,DropInPaths,MainPID")
        values = dict(row.split("=", 1) for row in fields.splitlines() if "=" in row)
        path = self.units / unit
        require(not path.is_symlink() and not values.get("DropInPaths"), f"发现自定义服务配置 · {unit}")
        if values.get("LoadState") == "not-found" and allow_missing and not path.exists():
            return None
        require(values.get("LoadState") == "loaded" and values.get("FragmentPath") == str(path)
                and path.is_file() and path.read_text(encoding="utf8") == (expected or self.service_text()),
                f"服务缺失、已自定义或与安装配置不一致 · {unit}")
        return values

    def running(self):
        state = self.inspect()["ActiveState"]
        require(state in {"active", "inactive", "failed"}, f"用户服务状态正在变化 · {state}")
        return state == "active"

    def healthy(self, release):
        """Only accept the expected systemd process running in the selected release."""
        conn = HTTPConnection("127.0.0.1", self.port, timeout=2)
        try:
            conn.request("GET", "/healthz")
            response = conn.getresponse()
            if response.status != 200:
                return False
            body = json.loads(response.read(1024))
            props = self.inspect()
            pid = int(props["MainPID"])
            return (props["ActiveState"] == "active" and pid > 0 and body["ok"] is True
                    and body["pid"] == pid and Path(f"/proc/{pid}/cwd").samefile(release))
        except (OSError, ValueError, KeyError, TypeError, HTTPException):
            return False
        finally:
            conn.close()

    def start(self, release, timeout=90):
        self.inspect()
        systemctl("start", self.name)
        end = time.monotonic() + timeout
        while True:
            if self.healthy(release):
                return
            if time.monotonic() >= end or self.inspect()["ActiveState"] in {"inactive", "failed"}:
                raise RuntimeError(f"健康检查失败，请查看 journalctl --user -u {self.name}")
            time.sleep(0.5)

    def stop(self):
        self.inspect()
        systemctl("stop", self.name)

    def configure_timer(self, before, after):
        # Refuse to take over units owned by another application.
        job = self.backup_text()
        timer = self.timer_text(after) if after else None
        self.inspect(self.job, allow_missing=not before, expected=job)
        old = self.timer_text(before) if before else ""
        installed = self.inspect(self.timer, allow_missing=not before, expected=old or timer)
        def apply(value):
            if value:
                atomic(self.units / self.job, job)
                atomic(self.units / self.timer, value)
            else:
                (self.units / self.timer).unlink(missing_ok=True)
                (self.units / self.job).unlink(missing_ok=True)
            systemctl("daemon-reload")
            if value:
                systemctl("enable", "--now", self.timer)

        if installed:
            systemctl("disable", "--now", self.timer)
        try:
            apply(timer)
        except (Exception, KeyboardInterrupt):
            if timer and (self.units / self.timer).is_file():
                systemctl("disable", "--now", self.timer)
            apply(old)
            raise
