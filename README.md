# ThoughtFlow

> **0.2 开发分支**　[启动新版知识首页和 Vditor 编辑器](docs/WORKSPACE.md)。用 `workspace serve` 打开本机独立测试库，网页和 VS Code 读写同一份 Markdown。下文的 `serve`、安装脚本和部署说明仍适用于 0.1.4。

个人学习与研究工作台 · 0.1.4 单用户开发版 · 2026-12-22

你可以从一段 AI 讨论、一篇手写笔记或一个 Jupyter Notebook 开始。下一次回来时，工作台会提示一个还值得想的问题。你可以回到原文、对照两次讨论的条件、做一次实验，或者暂时把这个分支搁下。结论由本人确认，每次修订可回看依据。

**部署选择**　可以在 Windows 本机使用，也可以在 Ubuntu 上搭建个人工作台。2 核 2 GB 服务器建议只承担笔记存储、SQLite 全文检索和后台整理。Notebook 的 Python 代码在访问网页的电脑或平板上运行，模型按需接外部 API。核心功能无需 GPT 账号、Docker、WSL 或 Node.js。

**升级前请检查访问范围。** 从 0.1.3 起打开首页即可使用，取消了网页的一次性链接和会话验证。任何能访问工作台的人都能读写资料、管理 MCP 客户端和调用已配置的模型。请先关闭对公网开放的转发，远程使用时推荐通过 SSH 隧道访问。MCP 的令牌与逐项读取授权保持独立。

| 场景 | 入口 | 知识库所在位置 |
|---|---|---|
| 多台电脑上的 AI 共享一个库 | [Remote MCP 与授权](docs/MCP.md) | 开启远程入口的同一套服务。客户端按条目和版本读取，写入先交草稿 |
| 个人服务器，多设备轮换访问 | [Ubuntu 部署](docs/DEPLOYMENT.md) | 新装默认用 `~/data/thoughtflow`，旧库沿用 `~/ThoughtFlowData` |
| 工作电脑独立使用 | Windows 下双击 `Start.cmd` | Windows 的 `%USERPROFILE%\ThoughtFlowData` |
| 体验合成示例 | Ubuntu 下用示例命令，Windows 下双击 `Example.cmd` | 各自用户目录下的 `ThoughtFlowExample` |

**先决定哪些资料可以上服务器。** 从 Windows 浏览器上传的文件会传给 Ubuntu 处理，笔记、提取的正文和保存的实验输出会留在服务器。服务器无法直接读取电脑的 `D:\资料`。需要留在工作电脑内的内容，继续使用独立的 Windows 库。两套安装不会自动同步。

## Ubuntu 单用户部署（2 核 2 GB）

推荐用普通 SSH 用户在 Ubuntu 24.04 LTS 上安装。需要 Python 3.12+、SQLite FTS5、Git 和可用的用户级 systemd。**先保存笔记、结束要收录的讨论，暂停 MCP、命令行登记和其他写入者。** 每次重启都会清空未收录的对话。

### 首次安装或接管 0.1.1

在电脑的 PowerShell 中建立 SSH 隧道，替换用户名和服务器地址。下文默认端口为 17838。自选端口时，隧道两端也改成同一端口。

```powershell
ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:17838:127.0.0.1:17838 ubuntu@your-server
```

在登录后的 Ubuntu 终端执行。私有仓库需要该用户已配置 GitHub 读取权限。已有新版克隆可直接进入工程目录。旧版 `~/ThoughtFlow` 应保留到确认升级成功。

```bash
sudo apt-get update
sudo apt-get install -y git python3 python3-venv
mkdir -p "$HOME/workspace"
git clone https://github.com/Rogerszzz/ThoughtFlow.git "$HOME/workspace/ThoughtFlow"
cd "$HOME/workspace/ThoughtFlow"
./scripts/install.sh HEAD
```

**自选目录和端口**时，用下列命令替换上面最后一行，首次安装只执行一次。只传需要改的参数即可。选择当前用户可写的独立目录。

```bash
./scripts/install.sh HEAD --install-dir "$HOME/services/thoughtflow" --port 18080
```

远程 MCP 需要可选依赖以及独立的 `THOUGHTFLOW_PUBLIC_ORIGIN` 配置。默认不开放，原有令牌继续限于本机。先保护工作台的外部入口，再按 [接入手册](docs/MCP.md) 添加远程客户端。

可用 `--data-dir`、`--backup-dir` 和 `--keep-releases` 另选知识库、备份目录和保留版本数。需要 MCP 或 PDF 时加 `--with-optional`。首次安装成功后，脚本保存设置到 `~/.config/thoughtflow/deploy.conf`。后续命令从这里读取配置。详见 [部署选项与已有安装](docs/DEPLOYMENT.md)。

同一个 Python 服务提供前端网页、Notebook 浏览器资源和后端 API，共用一个回环端口。无需单独构建或发布前端。保持 SSH 连接，在电脑浏览器打开 `http://127.0.0.1:17838/`。若部署和转发都使用 18080，请打开 `http://127.0.0.1:18080/`。可收藏首页，重启服务后继续用原地址。

### 日常操作

在服务器的源码仓库根目录运行。执行 `git pull` 或编辑源码不会改变运行中的版本。

| 操作 | 命令与影响 |
|---|---|
| 查看部署 | `./scripts/status.sh` 显示当前、上个版本、安装记录、数据位置与健康状态 |
| 升级 | `git pull --ff-only && ./scripts/deploy.sh HEAD`。也可传入已获取的可信标签或提交 SHA。切换前自动备份并在副本上验证 |
| 切换服务端口 | `./scripts/deploy.sh HEAD --port 18080`。将同时发布所选提交，健康检查通过后才保存新端口 |
| 回滚程序 | `./scripts/rollback.sh` 切回上一版，保留新增笔记与实验 |
| 备份数据 | `./scripts/backup.sh` 默认在 `~/backups/thoughtflow/` 生成归档和校验文件，原先运行的服务会重启 |
| 验证备份 | `./scripts/restore.sh "$archive"` 默认只演练。`archive` 为上一步输出的归档完整路径 |

程序默认位于 `~/apps/thoughtflow/releases/`，服务始终从安装目录下的 `current` 启动，默认保留三个受管版本。个人库、备份和 `~/.config/thoughtflow/model.env` 独立保存。遇到冲突的两套库、自定义服务或不兼容的数据格式，脚本会停止并提示检查。

- [部署与访问](docs/DEPLOYMENT.md) 覆盖目录、旧版接管、离线安装、SSH 转发、模型和 MCP、开机启动及排障。
- [升级、回滚与恢复](docs/UPGRADE.md) 说明如何选择版本、验证数据、恢复到新目录及显式替换同一知识库。
- [单用户数据边界](docs/STORAGE.md) 说明原始文件、授权和跨机迁移。备份含个人内容与授权状态，原始资料和模型密钥另行保管。

## Windows 本机部署

1. 安装含 SQLite FTS5 的 64 位 Python，建议 3.12。尚未在 Windows 真机验收。Windows 使用标准 Python 安装并保留 `py` 启动器，或确保 `python` 在 PATH 中可用。将压缩包完整解压到可写目录，例如 `D:\Apps\ThoughtFlow`。
2. **先双击 `Example.cmd`**。首次启动自动建立独立示例库并打开浏览器，选“打开对应笔记”。示例禁用继承的模型端点，端口为 17839。关闭时在命令窗口按 Ctrl+C。再次打开会保留上次测试内容。
3. **日常使用双击 `Start.cmd`**。默认使用 `%USERPROFILE%\ThoughtFlowData`，端口为 17838。首页默认空白引导，不自动加入样例。导入个人资料前先确认命令行显示的目录。
4. 服务只监听 `127.0.0.1`。浏览器未自动打开时，直接打开启动窗口打印的首页地址。运行期间保留窗口。关闭服务后没有后台进程继续整理。

需要自定库目录时，在工程根目录的 PowerShell 中执行。参数 `--root` 放在子命令前。

```powershell
py -3 -m thoughtflow --root "D:\ThoughtFlowData" serve
```

也可设置当前进程的 `THOUGHTFLOW_HOME`。推荐单一数据目录只启动一个工作台，多个获准的 MCP 客户端可同时连接。无需手工建立库表。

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

## Windows 下的可选 AI 和文档扩展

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

stdio 与远程 MCP 测试需要装有可选 SDK 的解释器，未安装时相关项标记为跳过。Ubuntu 运维测试在 Linux、Python 3.12+ 和 Git 齐备时执行，使用临时数据与模拟用户服务管理器。前端测试建议 Node.js 24。需要单独重跑容量烟测时，使用 `py -3 scripts/scale.py --count 50001`，只生成临时数据。部署和日常使用不依赖 Node.js。
