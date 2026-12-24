# 0.2 示例

从工程根目录双击 [Example.cmd](../Example.cmd) 或执行 `./example.sh`。进入[本机示例库](http://127.0.0.1:17840/) 后可按 [B01 演练](../docs/B01.md) 验证编辑、改名和提问。

[knowledge](knowledge/) 下是 19 篇 Markdown 模板，覆盖轨迹规划、系统动力学、频谱与对照实验。启动器为副本分配永久 ID。请在 `~/ThoughtFlow-02-example/knowledge/` 编辑，仓库中的模板不写入个人 ID。重复启动会保留修改。需要重新体验时另选一个新的 `--root`。

## 无密钥演练

在第二个终端，从仓库根目录运行以下命令。

```sh
python examples/demo_model.py
```

[模拟接口](demo_model.py) 只监听本机，默认根地址 `http://127.0.0.1:17841/v1`，可加 `--port` 更换。网页配置名称可填「本机演示」，模型 ID 填 `demo`，密钥留空。它根据请求类型返回固定示例，不调用外部模型，不做真实推理。
