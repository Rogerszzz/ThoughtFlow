# 0.2 验证说明

在仓库根目录运行。第一条命令只准备本地环境，随后使用安装依赖的解释器。

```sh
python scripts/start.py --prepare-only
.venv-02/bin/python scripts/verify.py
```

Windows PowerShell 第二行改用 `.\.venv-02\Scripts\python.exe scripts/verify.py`。脚本核对[发行清单](SOURCES.json)、当前文档链接、版本、启动入口、命令帮助、模板、[验收矩阵](TRACE.csv)与自动测试。它还执行 Python 和前端单元测试。所有文件演练只用临时目录。

## 浏览器验收

首次使用时进入 `workspace-ui` 运行 `npx playwright install chromium`，或使用环境变量 `CHROMIUM` 指定本机 Chromium 可执行文件。再从仓库根目录执行下列命令。

```sh
.venv-02/bin/python scripts/verify.py --browser
```

浏览器验证会创建临时数据目录并启动随机本机端口，模拟 VS Code 新建、移动和并发保存。用 Vditor 改写一处公式后逐字节检查其余原文。还会检查图谱交互、冲突合并、新建文件、手机宽度、模拟模型配置、手动分析、每日计划开关、来源跳转和连续追问。

定时派发、重启后不重复、失败处理和停用通过可控时钟测试。实际外部模型的回答质量、原生 Windows 双击、手机真机、长周期运行、线上服务和五万篇规模不在自动验收范围内。旧版性能数字与测试数量仅适用于[历史快照](../legacy/README.md)。
