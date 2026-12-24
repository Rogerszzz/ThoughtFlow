"""Loopback-only canned responses for a no-key walkthrough. No external inference."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json


def canned(data):
    if "focus" in data:
        existing = {frozenset(pair) for pair in data["existing"]}
        for a in data["focus"]:
            for note in data["notes"]:
                b = note["number"]
                if a != b and frozenset((a, b)) not in existing:
                    return json.dumps({"edges": [
                        dict(source=a, target=b, reason="演示关联 · 仅验证节点连线及理由展示，请自行核对。")
                    ]}, ensure_ascii=False)
        return '{"edges":[]}'
    if "notes" in data:
        if data.get("allowRead"):
            return '{"read":[1]}'
        notes = data["notes"]
        topics = [{
            "kind": "深化", "title": notes[0]["title"][:60] + "的适用条件",
            "summary": "演示建议 · 选择一个边界条件，说明结论何时会变化。",
            "why": "这是一条固定测试回复，用于验证来源跳转和历史记录。",
            "next": "打开引用笔记，写下一个假设和一个反例。",
            "sources": [1],
        }]
        if len(notes) > 1:
            topics.append({
                "kind": "关联", "title": "跨领域的模型验证方法",
                "summary": "演示建议 · 比较两个主题中如何验证假设。",
                "why": "固定回复仅用于演示跨主题引用，两篇资料的实际联系需回到原文核对。",
                "next": "从两篇笔记各选一条论断，比较其证据与适用范围。",
                "sources": [1, 2],
            })
        return json.dumps({"topics": topics}, ensure_ascii=False)
    return "本机演示回复，未调用真实模型。收到了选文和问题，已带入 %d 轮对话。" % len(data["history"])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            return self.send_error(404)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 1_000_000:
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
