"""Optional interoperability check with the independent MCP Python SDK. No external services."""
import asyncio
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
PYTHON = os.getenv("THOUGHTFLOW_PYTHON", sys.executable)


async def exercise(reader, writer):
    async with ClientSession(reader, writer) as client:
        hello = await client.initialize()
        assert hello.serverInfo.name == "thoughtflow"
        assert "禁止自动归档" in hello.instructions
        tools = await client.list_tools()
        assert len(tools.tools) == 10
        for tool in tools.tools:
            if tool.name.startswith("propose_"):
                assert "明确确认提交" in tool.description
        overview = await client.call_tool("get_graph_overview", {})
        assert overview.structuredContent["markdown"] == 29 and not overview.structuredContent["stale"]
        found = await client.call_tool("search_notes", {"query": "输入整形"})
        assert not found.isError and found.structuredContent["items"]
        note_id = found.structuredContent["items"][0]["id"]
        read = await client.call_tool("read_note", {"note_id": note_id})
        assert read.structuredContent["rev"] > 0
        related = await client.call_tool("get_related_notes", {"note_id": note_id})
        assert all(edge["kind"] == "markdown" for edge in related.structuredContent["items"])
        missing = await client.call_tool("propose_update", {"note_id": note_id})
        assert missing.isError


async def check(root):
    env = {**os.environ, "PYTHONUTF8": "1"}
    args = [PYTHON, "-m", "thoughtflow", "--root", str(root), "workspace"]
    subprocess.run(args + ["demo"], cwd=ROOT, check=True, env=env)
    proc = subprocess.Popen(args + ["serve", "--no-browser", "--port", "0"], cwd=ROOT,
                            stdout=subprocess.PIPE, text=True, encoding="utf-8", env=env)
    try:
        url = next(line.strip() for line in proc.stdout if line.startswith("http://127.0.0.1:"))
        port = str(httpx.URL(url).port)
        headers = {"Origin": url.rstrip("/"), "X-ThoughtFlow": "local"}

        def api(action, **data):
            res = httpx.post(url + "v2/" + action, headers=headers, json=data, trust_env=False)
            res.raise_for_status()
            return res.json()

        def snapshot():
            return {p: p.read_bytes() for p in (root / "knowledge").rglob("*.md")}

        files = snapshot()
        assert files
        access = api("access/issue", name="SDK 测试", scopes=["notes", "submit", "memory"])
        auth = {"Authorization": "Bearer " + access["token"]}
        async with httpx.AsyncClient(headers=auth, trust_env=False) as http:
            async with streamable_http_client(url + "mcp", http_client=http) as (r, w, _):
                await exercise(r, w)
        env["THOUGHTFLOW_MCP_TOKEN"] = access["token"]
        bridge = ["scripts/mcp_bridge.py", "--port", port]
        # Exercise the same restricted token-file option used by the tunnel wrapper on Linux.
        stdio = bridge.copy()
        stdio_env = env.copy()
        if os.name == "posix":
            token_file = root / "temp.token"
            token_file.touch(mode=0o600)
            token_file.write_text(stdio_env.pop("THOUGHTFLOW_MCP_TOKEN"), encoding="ascii")
            stdio += ["--token-file", str(token_file)]
        server = StdioServerParameters(command=PYTHON, args=stdio, cwd=ROOT, env=stdio_env)
        async with stdio_client(server) as (r, w):
            await exercise(r, w)
        subprocess.run([PYTHON, *bridge, "--check"], cwd=ROOT, env=env, check=True)
        subprocess.run([PYTHON, "examples/mcp_demo.py", "--port", port], cwd=ROOT, env=env, check=True)
        subprocess.run([PYTHON, "examples/mcp_demo.py", "--port", port], cwd=ROOT, env=env, check=True)
        assert api("review/list")["counts"]["pending"] == 4 and snapshot() == files
        api("access/revoke", id=access["id"])
        assert httpx.post(url + "mcp", headers=auth, json={}, trust_env=False).status_code == 401
        print("MCP SDK · Streamable HTTP + stdio · 4 proposals · no note changes · revoked")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        proc.stdout.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(check(Path(tmp)))
