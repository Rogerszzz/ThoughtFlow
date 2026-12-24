"""Check the active distribution, documentation and example on disposable data."""
import argparse
import ast
import csv
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
UI = ROOT / "workspace-ui"
sys.path.insert(0, str(ROOT))

from thoughtflow import VERSION
from thoughtflow.workspace.examples import create_demo, EXAMPLES
from thoughtflow.workspace.sync import Workspace
from thoughtflow.workspace.mcp_api import TOOLS


def read(path):
    return path.read_text(encoding="utf-8")


def require(ok, message):
    if not ok:
        raise SystemExit(f"校验失败 · {message}")


def check_distribution(manifest):
    versions = [manifest["version"], json.loads(read(UI / "package.json"))["version"],
                json.loads(read(UI / "package-lock.json"))["version"]]
    require(all(value == VERSION for value in versions), f"版本不一致 {versions}")
    require(VERSION in read(ROOT / "README.md"), "README 版本")
    for name in manifest["entrypoints"] + manifest["dependencies"]:
        require((ROOT / name).is_file(), name)
    for name in ["Start.cmd", "Example.cmd", "start.sh", "example.sh"]:
        body = read(ROOT / name).replace("\\", "/")
        require("scripts/start.py" in body and ("--example" in body) == name.lower().startswith("example"),
                f"启动器 {name}")
    for command in manifest["service"]:
        launcher = ROOT / f"{command}.sh"
        require(f"scripts/manage.py {command}" in read(launcher), launcher.name)
        require(f"./{command}.sh" in read(DOCS / "SERVICE.md"), f"缺少命令说明 {command}")
        subprocess.run([sys.executable, "scripts/manage.py", command, "--help"], cwd=ROOT,
                       check=True, stdout=subprocess.DEVNULL, timeout=15)
        if sys.platform == "linux":
            require(os.access(launcher, os.X_OK), f"不可执行 {launcher.name}")
            subprocess.run(["sh", "-n", str(launcher)], check=True)


def check_docs(manifest):
    docs = [ROOT / "README.md", ROOT / "DECISIONS.md", ROOT / "examples/README.md",
            *sorted(DOCS.rglob("*.md"))]
    for page in docs:
        source = re.sub(r"```.*?```", "", read(page), flags=re.S)
        source = re.sub(r"`[^`\n]*`", "", source)
        for link in re.findall(r"\]\(([^)\n]+)\)", source):
            url = urlsplit(link)
            if not url.scheme and not url.netloc and url.path:
                target = (page.parent / unquote(url.path)).resolve()
                require(target.is_relative_to(ROOT) and target.exists(), f"{page.name} → {link}")

    tests = {node.name for path in (ROOT / "tests").rglob("test_*.py")
             for node in ast.walk(ast.parse(read(path))) if isinstance(node, ast.FunctionDef)}
    rows = list(csv.DictReader(read(DOCS / "TRACE.csv").splitlines()))
    require(rows, "空验收矩阵")
    for row in rows:
        require((DOCS / row["document"]).is_file() and row["test"] in tests, row["area"])
    documented = re.findall(r"^\| `(\w+)[^`]*` \|", read(DOCS / "WORKSPACE.md"), re.M)
    require(sorted(documented) == sorted(manifest["cli"]), "命令索引与发行清单不一致")
    names = [tool["name"] for tool in TOOLS]
    require(names == manifest["mcpTools"], "MCP 工具与发行清单不一致")
    documented_tools = re.findall(r"^\| `(\w+)` \|", read(DOCS / "MCP.md"), re.M)
    require(sorted(names) == sorted(documented_tools), "MCP 文档与实现不一致")
    config = json.loads(read(ROOT / "examples/mcp-stdio.json"))["mcpServers"]["thoughtflow"]
    require(config["args"][-2:] == ["--port", "17839"] and "env" not in config, "MCP 示例配置")
    for style in ("oauth", "bearer"):
        path = ROOT / "examples" / f"opencode-{style}.json"
        entry = json.loads(read(path))["mcp"]["servers"]["thoughtflow"]
        require(entry["url"] == "https://mcp.example.com/mcp", path.name)
        if style == "oauth":
            require(entry["oauth"]["redirect_uri"] in read(DOCS / "REMOTE_MCP.md"), "OAuth 回调示例")
        else:
            require(entry["headers"]["Authorization"] == "Bearer {env:THOUGHTFLOW_MCP_TOKEN}", "外部令牌示例")
    for script in ("scripts/remote_mcp.py", "scripts/check_remote.py", "scripts/mcp_bridge.py"):
        subprocess.run([sys.executable, script, "--help"], cwd=ROOT, stdout=subprocess.DEVNULL, check=True)
    if sys.platform == "linux":
        launcher = ROOT / "examples/tunnel-stdio.sh"
        require(os.access(launcher, os.X_OK), launcher.name)
        subprocess.run(["sh", "-n", str(launcher)], check=True)
    print(f"{len(names)} 个 MCP 工具 · {len(docs)} 份文档 · {len(rows)} 项验收映射 · {len(documented)} 条命令", flush=True)


def check_example(manifest):
    require(EXAMPLES == ROOT / manifest["templates"], "模板位置")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "示例 库"
        for verb in manifest["cli"]:
            subprocess.run([sys.executable, "-m", "thoughtflow", "--root", str(root),
                            "workspace", verb, "--help"], check=True, cwd=ROOT,
                           stdout=subprocess.DEVNULL, timeout=20)
        create_demo(root)
        graph = Workspace(root).graph()
        pairs = {frozenset((e["source"], e["target"])) for e in graph["edges"]}
        actual = dict(notes=len(graph["nodes"]), directed=len(graph["edges"]),
                      pairs=len(pairs), issues=len(graph["issues"]))
        require(actual == manifest["expected"], f"示例图谱 {actual}")
        print(f"示例图谱通过 · {actual}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="验证 ThoughtFlow 0.2 本地工程")
    parser.add_argument("--browser", action="store_true", help="额外运行 Chromium 端到端测试")
    parser.add_argument("--service", action="store_true", help="Linux 临时仓库安装、升级和回滚演练")
    parser.add_argument("--mcp", action="store_true", help="额外运行 MCP Python SDK 互通演练")
    args = parser.parse_args()
    manifest = json.loads(read(DOCS / "SOURCES.json"))
    check_distribution(manifest)
    check_docs(manifest)
    check_example(manifest)
    npm = shutil.which("npm")
    require(npm, "需要 npm，请先准备运行环境")
    subprocess.run([sys.executable, "-m", "unittest", "discover", "-b", "-s", "tests"], cwd=ROOT, check=True)
    subprocess.run([npm, "run", "build"], cwd=UI, check=True)
    subprocess.run([npm, "test"], cwd=UI, check=True)
    if args.browser:
        subprocess.run([npm, "run", "test:browser"], cwd=UI, check=True,
                       env={**os.environ, "PYTHON": sys.executable})
    if args.mcp:
        sdk = os.getenv("THOUGHTFLOW_MCP_TEST_PYTHON") or sys.executable
        for test in ("mcp_sdk_smoke.py", "oauth_sdk_smoke.py"):
            subprocess.run([sdk, "tests/" + test], cwd=ROOT, check=True, timeout=90,
                           env={**os.environ, "THOUGHTFLOW_PYTHON": sys.executable})
    if args.service:
        subprocess.run([sys.executable, "tests/service_smoke.py"], cwd=ROOT, check=True)
    print(f"ThoughtFlow {VERSION} 校验通过")


if __name__ == "__main__":
    main()
