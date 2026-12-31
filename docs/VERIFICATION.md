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

手动验收[系统设置](WORKSPACE.md#系统设置)时，分别打开五个分区并刷新网页，核对当前页和已保存的值。确认「草稿审核」保留审批入口，MCP 客户端可在设置页管理。前台示例库应提示未托管，无法修改另一实例的备份计划。

定时派发、重启后不重复、失败处理和停用通过可控时钟测试。实际外部模型的回答质量、原生 Windows 双击、手机真机、长周期运行、线上服务需要额外验证。

## 模型密钥

[密钥测试](../tests/test_credentials.py)使用临时目录和虚构密钥。验收时用个人库为同一根地址添加两份配置，分别保存不同密钥，重启后检查两者的密钥状态。编辑一份配置，先验证留空保留，再更换地址或清除密钥，另一份配置应不受影响。检查设置响应、工作区文件和备份中均无密钥。另测环境密钥仅在地址匹配时可用。示例库的网页密钥应在停服后失效。

## 文件库专项

[专项测试](../tests/test_projection.py)覆盖空闲零扫描、图谱损坏与并发、每日和每周计划、原文故障隔离及旧版迁移。[原生平台用例](../tests/test_native.py)可以独立运行。Linux 下模拟缺失的 Windows 目录属性和重解析点，原生 Windows 仍需实机复验。

```powershell
.\.venv-02\Scripts\python.exe -m unittest discover -s tests -p test_native.py -v
```

[性能结果和复测命令](PERFORMANCE.md)单独记录 5,000 和 50,000 篇合成数据测试，常规验证不创建大型数据集。

## Linux 用户服务演练

在 Git 检出目录中使用 Python 3.12+、Git、Node.js 和 npm。以下命令需要安装依赖所需的网络，也可和 `--browser` 一起执行。

```sh
.venv-02/bin/python scripts/verify.py --service
```

[隔离演练](../tests/service_smoke.py) 使用临时 HOME、两个本地 Git 仓库、真实 Python 虚拟环境和前端构建，按[服务指南](SERVICE.md)调用八个入口。在临时目录模拟 systemctl 命令，实际启动和停止本机 HTTP 服务。覆盖重复安装、备份计划、清理预览与实际删除、定时备份后的自动清理、远端更新、启动失败恢复、手动回滚和停服升级。另有[保留策略测试](../tests/test_retention.py)覆盖跨年、北京时间零点、重叠周期、版本保护和异常目录。环境装有 systemd-analyze 时额外验证三个用户单元的语法。

隔离演练单独指定程序、配置、工作区和备份路径，包括中文与空格。验证不重复传参时脚本仍能找到实例，隧道能读到托管端口和专用凭据。核对每日备份后模型密钥仍可用，备份副本不含密钥。另有单元测试检查前台旧库选择、早期用户服务识别和配置目录冲突。

演练不会访问实际用户管理器或云服务器。仅在专用测试实例执行真实定时器验证。记录原值，通过「系统设置 → 数据备份」改动时间与保留范围，核对 `./status.sh`、`./cleanup.sh --dry-run` 和 `systemctl --user list-timers`，重启工作台后确认设置保留。检查定时备份完成后服务恢复，最后还原计划。登录退出、主机重启、反向代理和实际机器的磁盘占用需在部署环境另外验证。

## MCP 联调

自动测试核对初始化说明和四个提交工具的描述都包含主动指定、完整预览与明确确认要求。实际客户端请在示例库另行试用。先只提问，再要求整理，随后要求改写。每一步检查待审数量不变。明确确认最后一版后，应只出现这版草稿，原文件保持不变。再用另一主题试一次取消和单独的记忆建议。客户端能否遵循提示词需要分别验证。

基础测试包含 [MCP 与审核](../tests/test_mcp.py)，覆盖权限、重复提交、拒绝、合并、移动、过期预览、并发批准和恢复。默认验证还会将十个工具的注册表与发行清单、工具表及示例配置比对。`--browser` 增加客户端授权和撤销、真文件批准、差异、冲突与手工编辑、移动宽度、审核历史、批准和移除记忆等[交互演练](../workspace-ui/test/reviews.mjs)。`--service` 还会核对每日备份不带授权、升级回滚前后原库授权和待审草稿仍可用。

可选使用独立的 MCP Python SDK 客户端验证 Streamable HTTP 与 stdio。SDK 仅用于验收。以下命令以 Linux 或 macOS 为例，先按页首指引准备工作台环境。

```sh
python -m venv "$HOME/.venvs/thoughtflow-mcp-check"
sdk="$HOME/.venvs/thoughtflow-mcp-check/bin/python"
"$sdk" -m pip install "mcp==1.30.0" "cryptography==51.0.1"
THOUGHTFLOW_MCP_TEST_PYTHON="$sdk" .venv-02/bin/python scripts/verify.py --mcp
```

[互通脚本](../tests/mcp_sdk_smoke.py)只启动临时示例库，分别初始化两种连接、发现工具、检索和读取，运行检查命令后重复提交四类草稿，比对所有 Markdown 字节没有改变，最后撤销授权。可将 `--mcp --browser --service` 一起使用。本机演练不使用真实云模型、旧版插件或外网。远程 OAuth 的本地测试见下文。

## 远程 MCP 与 OAuth

默认检查包含[远程接口和授权边界](../tests/test_remote_mcp.py)、[诊断脚本和代理模板](../tests/test_remote_check.py)。校验回调匹配、权限缩减、拒绝授权、错误资源、错配的 PKCE、凭据过期、刷新重放、撤销、重启、独立恢复以及远程与本机端口的隔离。浏览器检查新增[配对码与授权界面](../workspace-ui/test/remote.mjs)。服务演练会核对升级和回滚后的远程绑定以及备份排除项。

`--mcp` 还运行 [OAuth SDK 演练](../tests/oauth_sdk_smoke.py)。它生成临时测试证书，通过本机 TLS 测试代理访问真实的独立上游，验证 SDK 自动发现、注册、授权、刷新、草稿、诊断与撤销。SDK 环境需安装 `cryptography`。此项用 HTTP 客户端模拟浏览器确认，不需要真实 Nginx 或 OpenAI 凭据。它不能替代实际域名、云端客户端和 Tunnel 的联调。

## 图片回归

完整校验会在临时工作区验证格式、容量、去重、路径隔离、缺图处理、整库备份恢复及单篇 ZIP 中的文件字节。加 `--browser` 后还会在 Chromium 中粘贴真实剪贴板图片，切换两种模式并保存重开，核对图片说明、替换、移除、外链不加载和导出结果。测试只使用临时库和测试图。
