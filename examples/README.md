# 0.2 示例

从工程根目录双击 [Example.cmd](../Example.cmd) 或执行 `./example.sh`。进入[本机示例库](http://127.0.0.1:17840/) 后可按 [B01 演练](../docs/B01.md) 验证编辑、改名和提问。

[knowledge](knowledge/) 下是 19 篇 Markdown 模板，覆盖轨迹规划、系统动力学、频谱与对照实验。启动器为副本分配永久 ID。请在 `~/ThoughtFlow-02-example/knowledge/` 编辑，仓库中的模板不写入个人 ID。重复启动会保留修改。需要重新体验时另选一个新的 `--root`。

## 无密钥演练

在第二个终端，从仓库根目录运行以下命令。

```sh
python examples/demo_model.py
```

[模拟接口](demo_model.py) 只监听本机，默认根地址 `http://127.0.0.1:17841/v1`，可加 `--port` 更换。网页配置名称可填「本机演示」，模型 ID 填 `demo`，密钥留空。它根据请求类型返回固定示例，不调用外部模型，不做真实推理。

## 用四条草稿试用 MCP

- **直接体验审核**。在新示例库点击「草稿审核 → 载入示例草稿」。无需令牌和模型。试着将「模态参与因子」合并到已有笔记，或调整路径后批准。
- **从客户端提交**。在另一份尚未加载草稿的示例库创建客户端，勾选笔记、草稿、记忆。启动器默认端口为 17840。第二个终端中运行 `python scripts/mcp_bridge.py --port 17840 --check`，再执行 `python examples/mcp_demo.py --port 17840`。按提示输入示例令牌。[示例脚本](mcp_demo.py)会确认示例标记并查询真实笔记，重复执行请沿用同一令牌。
- [stdio 配置模板](mcp-stdio.json)默认为个人库端口，请按[接入文档](../docs/MCP.md)修改解释器、脚本路径和端口。模板不包含令牌。

两种演练使用相同的轨迹与振动主题。已改名、已存在相同路径或已经引用目标时可能拒绝建议，请保留当前示例，另选新目录体验。

## 连接其他设备

| 场景 | 示例 |
| --- | --- |
| OpenCode V2 通过 OAuth 连接 | [opencode-oauth.json](opencode-oauth.json)，示例回调为 `http://127.0.0.1:35432/callback` |
| OpenCode V2 使用独立令牌 | [opencode-bearer.json](opencode-bearer.json)，从环境读取已获远程授权的凭据 |
| 专用 HTTPS 代理 | [thoughtflow-mcp.conf](nginx/thoughtflow-mcp.conf)，上游指向 17842 |
| OpenAI Secure MCP Tunnel | [tunnel-stdio.sh](tunnel-stdio.sh)，只连接本机 17839，需准备专用令牌文件 |

以上模板默认不启用。请按[远程接入说明](../docs/REMOTE_MCP.md)替换自己的地址、回调和端口。两个 OpenCode 示例二选一，不要直接覆盖已有配置。
