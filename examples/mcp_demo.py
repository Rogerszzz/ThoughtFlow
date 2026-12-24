"""Propose four changes to the optional 19-note example vault, never the personal vault."""


def recipe(call):
    def locate(title):
        hits = call("search_notes", query=title)["items"]
        target = next((h for h in hits if h["title"] == title), None)
        if not target:
            raise RuntimeError("示例笔记不存在 · " + title)
        return call("read_note", note_id=target["id"])

    source = "示例演练 · 轨迹与振动"
    shape = locate("输入整形")
    motion = locate("四阶 S 形轨迹")
    spectrum = locate("加速度频谱")
    return [
        call("propose_note", path="运动控制/系统动力学/模态参与因子.md",
             question="同一段加速度指令为什么对两个模态的激励不同？",
             content="## 从力的方向理解模态参与\n\n把外力投影到模态振型上，可以比较不同模态受到的激励。"
                     "在质量归一化的模态坐标下，第 $r$ 阶广义力为\n\n"
                     "$$\nQ_r(t)=\\phi_r^{\\mathsf T}F(t)\n$$\n\n"
                     "保持激励时序不变，改变施力位置，观察各阶幅值的变化。再回到 [[残余振动与系统模态]] 核对。\n",
             reason="从频谱拓展到施力位置与振型的关系。", source=source, request_id="demo-note"),
        call("propose_memory", key="学习方式", content="先解释物理量之间的关系，再设计一组可复现的对照实验。",
             reason="后续讲解时保留从物理直觉到验证的顺序。", request_id="demo-memory", source=source),
        call("propose_links", note_id=motion["id"], base_rev=motion["rev"],
             target_ids=[spectrum["id"]], reason="轨迹平滑性和结构响应可以通过加速度频谱联系起来。",
             source=source, request_id="demo-links"),
        call("propose_update", note_id=shape["id"], base_rev=shape["rev"], mode="append",
             question="比较两组整形器时，该从哪个时刻计算到位时间？",
             content="## 比较到位时间\n\n统一从原始指令开始计时，分别记录整形增加的时长和运动结束后的衰减时间。"
                     "固定终点误差带与持续时间，再比较两组记录。\n",
             source=source, reason="补充一个可复现的计时口径，避免漏掉整形带来的延迟。", request_id="demo-update"),
    ]


if __name__ == "__main__":
    import argparse
    from getpass import getpass
    from http.client import HTTPException
    import os
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.mcp_bridge import Client

    parser = argparse.ArgumentParser(description="通过 MCP 为示例库提交四条草稿")
    parser.add_argument("--port", type=int, default=17840)
    args = parser.parse_args()
    try:
        client = Client(args.port, os.environ.get("THOUGHTFLOW_MCP_TOKEN") or getpass("示例库令牌 "))
        info = client.initialize()
        if "thoughtflow/demo" not in info["capabilities"].get("experimental", {}):
            sys.exit("该服务不是示例库，已停止")
        if len(client.request("tools/list")["tools"]) != 10:
            sys.exit("请为示例客户端勾选笔记、草稿和记忆权限")
        summary = client.call("get_graph_overview")
        print("示例库", summary["notes"], "篇，原文引用", summary["markdown"], "条，AI 关联", summary["ai"], "条")
        if summary["stale"]:
            print("图谱可能滞后，可在网页选择立即刷新图谱")
        for result in recipe(client.call):
            print(result["draft_id"], result["state"])
    except (OSError, HTTPException, RuntimeError, ValueError) as exc:
        sys.exit(f"示例未完成 · {exc}")
