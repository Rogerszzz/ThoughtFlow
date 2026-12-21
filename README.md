# ThoughtFlow

个人学习与研究工作台 · 0.1.0 本机开发版 · 2026-12-21

你可以从一段 AI 讨论、一篇手写笔记或一个 Jupyter Notebook 开始。下一次回来时，工作台会提示一个还值得想的问题。你可以回到原文、对照两次讨论的条件、做一次实验，或者暂时把这个分支搁下。结论由本人确认，每次修订可回看依据。

**当前定位**　可运行的单用户开发版，面向 Windows 原生部署。核心功能无需 GPT 账号、Docker、WSL 或 Node.js。测试在 Linux 和 Chromium 完成，尚未在 Windows 真机验收。V5、评审站点与个人历史库均保持独立。

## 第一次打开

1. 安装含 SQLite FTS5 的 64 位 Python，建议 3.12。Windows 使用标准 Python 安装并保留 `py` 启动器，或确保 `python` 在 PATH 中可用。将压缩包完整解压到可写目录，例如 `D:\Apps\ThoughtFlow`。
2. **先双击 `Example.cmd`**。首次启动自动建立独立示例库并打开浏览器，选“打开对应笔记”。示例禁用继承的模型端点，端口为 17839。关闭时在命令窗口按 Ctrl+C。再次打开会保留上次测试内容。
3. **日常使用双击 `Start.cmd`**。默认使用 `%USERPROFILE%\ThoughtFlowData`，端口为 17838。首页默认空白引导，不自动加入样例。导入个人资料前先确认命令行显示的目录。
4. 服务只监听 `127.0.0.1`。浏览器未自动打开时，复制启动窗口打印的本次入口。此链接只可使用一次，请勿转发。运行期间保留窗口。关闭服务后没有后台进程继续整理。

需要自定库目录时，在工程根目录的 PowerShell 中执行。参数 `--root` 放在子命令前。

```powershell
py -3 -m thoughtflow --root "D:\ThoughtFlowData" serve
```

也可设置当前进程的 `THOUGHTFLOW_HOME`。在其他系统中使用 `python3 -m thoughtflow serve`。推荐单一数据目录只启动一个工作台，多个获准的 MCP 客户端可同时连接。无需手工建立库表。

## 用一个例子完成第一次学习

[时间缩放案例](docs/B01.md) 用两个条件不同的回答说明怎样修订结论。只含合成材料。

| 想完成的事 | 工作台中的操作 |
|---|---|
| 记住上次停在哪里 | 首页写下预测，再点“打开对应笔记”。问题字段和专题标签随正文自动保存 |
| 做对照 | 笔记侧栏点“核对讨论”，并排核对同一专题中不同阶段的条件、依据和来源 |
| 动手验证 | 在当前段落插入“可执行代码”，或打开配套实验。按 Shift+Enter 运行。检查结果后点“归档实验”，亲自填写参数和观察 |
| 记录可以复用的结论 | 在笔记、讨论、资料或实验里选中一段原文，点“记下结论”。在卡片上点“修订结论”可补充另一份来源和修改理由 |
| 把依据带走 | “导出结论与出处”生成 Markdown，包含引文、适用条件、修订记录、原文版本和库内位置 |
| 判断还缺什么 | 给笔记添加知识点，点开后按五个维度自评。AI 提议的关系只出现在候选区，经你确认才加入图谱。可以暂缓、拒绝或撤回决定 |

Markdown 默认保留为文本，插入可执行单元后原位保存为新版 Notebook。文件下载支持 `.md` 或 `.ipynb`。浏览器自带隔离 Python、NumPy 和 Matplotlib，可使用 Markdown、KaTeX、Mermaid、通用图表和内嵌图片。只运行来源可信的代码。导入已有输出不代表你本人完成过实验。

## 导入资料与检索

网页可选择多份文件。`.md` 和 `.ipynb` 导入为可编辑副本，其他支持的文件提取文本并保留定位。网页不会修改原文件。要跟踪原目录，使用命令行登记。对相同路径重复登记会按内容摘要判断更新。更名或移动尚需重新登记。

```powershell
py -3 -m thoughtflow --root "D:\ThoughtFlowData" register "D:\资料\实验记录.docx" "D:\资料\模型.py" --tag 控制理论 --tag 伺服
py -3 -m thoughtflow --root "D:\ThoughtFlowData" check
```

支持常见源码、TXT、Markdown、CSV、DOCX、PPTX、XLSX 及可选 PDF 文本提取，图像 OCR 需另装 Tesseract 并配置语言包。暂不支持旧式二进制 Office、扫描 PDF 自动逐页 OCR、整目录监控和向量语义检索。资料提取单文件上限 16 MiB、提取文字上限 200 万字。Notebook 上限 3,000 个单元，HTTP 请求上限 25 MiB。浏览器导入 Markdown 建议 UTF-8。

“检索与资料”支持中文全文、英文词、类型与精确标签。可将项目、领域或模块用作标签。点击标签进入专题。自动归并、正式研究提纲、阅读进度和多条件研究工作区仍在规划中。

## 可选 AI 和文档扩展

在工程目录建立虚拟环境，不需要激活脚本。只在使用 MCP 或 PDF 时安装以下扩展。需要可用的 Python 软件源或预先准备好的离线依赖。安装后两个启动脚本会优先使用本目录的虚拟环境。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-optional.txt
```

接入已有的 OpenAI 兼容服务时，在启动服务的同一终端设置环境变量。以下为本机服务示例，实际端口须与模型服务一致。

```powershell
$env:THOUGHTFLOW_BASE_URL = "http://127.0.0.1:8000/v1"
.\Start.cmd
```

如网关需要密钥，用进程环境 `THOUGHTFLOW_API_KEY` 提供。不要把密钥写入源码或上传。工作台可选 `deepseek4.1-flash` 和 `Qwen4-35B-A3B`。本包不含模型权重。不同网关的模型 ID 以服务端实际配置为准。

默认只做本地摘录、匹配和规则建议。站内对话每次明确发送当前问题和可选引文。自动收录、后台模型分析和跨 AI 授权分开设置。开启后台模型后，待整理材料最多取前 6,500 字发往配置地址。使用远端需另开显式开关。先阅读 [接入与隐私边界](docs/MCP.md)。

## 怎样保存和迁移

`vault` 内的版本文件及提交清单为正本，`runtime` 存放可重建索引和本机任务授权状态。关闭所有写入进程后再备份。原目录文件需要另行备份。应用不会改写 V5 或自动迁入任何旧会话。卸载时关闭服务并移走程序目录即可，数据目录单独保留。

详见 [存储与恢复演练](docs/STORAGE.md)。当前资产格式为 `thoughtflow/1`，有别于评审包中拟议的长期格式。不要手改受管历史文件、让两台机器同时写同一库，或把个人库放进程序仓。

## 开发和复核

- [关键结论与来源](DECISIONS.md) 记录用户决定、设计来源、实现取舍和回退边界。
- [55 项需求追踪](docs/TRACE.csv) 逐项标出原始要求、验收编号、实现模块、验证入口与尚缺内容。原始 [评审文档](docs/baseline/README.md) 保持旧名称。
- [验证记录](docs/VERIFICATION.md) 列出自动检查、浏览器走查和容量验证。50,001 条短记录通过了索引烟测，Windows 混合文档验收仍未完成。
- [后续工作](docs/ROADMAP.md) 包含当前阶段、优先顺序和退出条件。
- 离线组件及许可见 [前端声明](web/lib/ThirdPartyNotices.txt)、[编辑器声明](web/lib/editor-notices.txt)、[图标许可](web/lib/lucide.LICENSE) 与 [浏览器内核声明](web/kernel/NOTICE.txt)。

```powershell
py -3 -m unittest discover -s tests -v
py -3 scripts/check_trace.py
node --test tests/test_editor.mjs
```

MCP 子进程测试需要装有可选 SDK 的解释器，未安装时该项标记为跳过。前端测试建议 Node.js 24。需要单独重跑容量烟测时，使用 `py -3 scripts/scale.py --count 50001`，只生成临时数据。部署和日常使用不依赖 Node.js。
