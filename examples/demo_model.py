"""Loopback-only canned responses for a no-key walkthrough. No external inference."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json


def canned(data):
    if "notes" in data:
        first = data["notes"][0]["title"]
        return json.dumps({"topics": [{
            "kind": "深化", "title": first + "的适用条件",
            "summary": "演示建议 · 选择一个边界条件，说明结论何时会变化。",
            "why": "这是一条固定测试回复，用于验证来源跳转和历史记录。",
            "next": "打开引用笔记，写下一个假设和一个反例。",
            "sources": [1],
        }]}, ensure_ascii=False)
    return "本机演示回复，未调用真实模型。收到了选文和问题，已带入 %d 轮对话。" % len(data["history"])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            return self.send_error(404)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 200_000:
                return self.send_error(413)
            request = json.loads(self.rfile.read(size))
            message = json.loads(request["messages"][-1]["content"])
            result = canned(message)
        except (ValueError, KeyError, IndexError, TypeError):
            return self.send_error(400)
        data = json.dumps({"choices": [{"message": {"content": result}}]}, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="只返回固定内容的本机模拟模型")
    parser.add_argument("--port", type=int, default=17841)
    opts = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", opts.port), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}/v1", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
