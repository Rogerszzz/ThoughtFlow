"""Cross-platform local launcher. Never invokes systemd, Git or a cloud host."""
import argparse
import hashlib
import json
from pathlib import Path
import os
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".venv-02"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
UI = ROOT / "workspace-ui"
OUT = UI / "dist"


def run(*args, cwd=ROOT):
    subprocess.run([str(a) for a in args], check=True, cwd=cwd)


def fingerprint(paths):
    result = hashlib.sha256()
    for p in sorted(paths):
        result.update(p.relative_to(ROOT).as_posix().encode())
        result.update(p.read_bytes())
    return result.hexdigest()


def prepare(rebuild):
    deps = ROOT / "requirements-workspace.txt"
    if not PYTHON.exists():
        run(sys.executable, "-m", "venv", ENV)
    check = ENV / ".installed"
    wanted = fingerprint([deps])
    if rebuild or not check.exists() or check.read_text() != wanted:
        run(PYTHON, "-m", "pip", "install", "-r", deps)
        check.write_text(wanted)

    check = OUT / ".built"
    wanted = fingerprint([UI / n for n in ("package.json", "package-lock.json", "build.mjs", "index.html")]
                         + [p for p in (UI / "src").rglob("*") if p.is_file()])
    required = ("app.js", "app.css", "index.html", "vendor/lute.js", "vendor/vditor.js")
    if (rebuild or not check.exists() or check.read_text() != wanted
            or not all((OUT / file).exists() for file in required)):
        npm = shutil.which("npm")
        if not npm:
            raise SystemExit("请安装 Node.js 20+ 和 npm，重新打开终端后再启动。")
        run(npm, "ci", "--no-audit", "--no-fund", cwd=UI)
        run(npm, "run", "build", cwd=UI)
        check.write_text(wanted)


def default_root(example=False):
    home = Path.home()
    root = home / "examples" / "thoughtflow" if example else home / "thoughtflow"
    legacy = home / ("ThoughtFlow-02-example" if example else "ThoughtFlow-02")
    if not (root / ".thoughtflow-workspace.json").is_file() and (legacy / ".thoughtflow-workspace.json").is_file():
        return legacy
    return root


def main():
    p = argparse.ArgumentParser(description="ThoughtFlow 0.2 本地启动器")
    p.add_argument("--root", type=Path, help="可选，覆盖默认工作区目录")
    p.add_argument("--example", action="store_true", help="使用独立示例库")
    p.add_argument("--port", type=int, help="个人库默认 17839，示例库默认 17840")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--prepare-only", action="store_true", help="只准备环境，不创建库或启动服务")
    p.add_argument("--rebuild", action="store_true", help="重新安装依赖并构建前端")
    args = p.parse_args()
    if sys.version_info < (3, 12):
        p.error("需要 Python 3.12 或更新版本")
    port = args.port if args.port is not None else (17840 if args.example else 17839)
    if not 0 <= port <= 65535:
        p.error("端口无效")
    root = (args.root or default_root(args.example)).expanduser().resolve()
    prepare(args.rebuild)
    if args.prepare_only:
        return
    cli = [PYTHON, "-m", "thoughtflow", "--root", root, "workspace"]
    if not (root / ".thoughtflow-workspace.json").is_file():
        run(*cli, "demo" if args.example else "init")
    marker = root / "runtime" / "demo-vault"
    if marker.is_file() != args.example:
        p.error("工作区类型不匹配，请为个人库和示例库选择不同的目录")
    if args.example and marker.read_text() != json.loads((root / ".thoughtflow-workspace.json").read_text())["vault"]:
        p.error("示例库标记不匹配")
    run(*cli, "serve", "--port", port, *(["--no-browser"] if args.no_browser else []))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
    except OSError as exc:
        sys.exit(f"无法启动工作区 · {exc}")
