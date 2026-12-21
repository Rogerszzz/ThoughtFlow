# ThoughtFlow

个人学习与研究工作台 · 0.1.1 单用户开发版 · 2026-12-21

你可以从一段 AI 讨论、一篇手写笔记或一个 Jupyter Notebook 开始。下一次回来时，工作台会提示一个还值得想的问题。你可以回到原文、对照两次讨论的条件、做一次实验，或者暂时把这个分支搁下。结论由本人确认，每次修订可回看依据。

**部署选择**　可以在 Windows 本机使用，也可以在 Ubuntu 上搭建个人工作台。2 核 2 GB 服务器建议只承担笔记存储、SQLite 全文检索和后台整理。Notebook 的 Python 代码在访问网页的电脑或平板上运行，模型按需接外部 API。核心功能无需 GPT 账号、Docker、WSL 或 Node.js。

| 场景 | 入口 | 知识库所在位置 |
|---|---|---|
| 个人服务器，多设备轮换访问 | 下方 Ubuntu 部署步骤 | Ubuntu 的 `~/ThoughtFlowData` |
| 工作电脑独立使用 | Windows 下双击 `Start.cmd` | Windows 的 `%USERPROFILE%\ThoughtFlowData` |
| 体验合成示例 | Ubuntu 下用示例命令，Windows 下双击 `Example.cmd` | 各自用户目录下的 `ThoughtFlowExample` |

**先决定哪些资料可以上服务器。** 从 Windows 浏览器上传的文件会传给 Ubuntu 处理，笔记、提取的正文和保存的实验输出会留在服务器。服务器无法直接读取电脑的 `D:\资料`。需要留在工作电脑内的内容，继续使用独立的 Windows 库。两套安装不会自动同步。

## Ubuntu 单用户部署（2 核 2 GB）

以 Ubuntu 24.04 LTS、普通 SSH 用户、Python 3.12 和默认 SSH 端口为例。若 Windows 正在运行本机工作台，请先释放本地 `17838` 端口。已有的 Nginx、Jupyter Server 和 code-server 无需改动。保留回环监听，不向公网开放工作台端口。

### 1. 从电脑上传并建立隧道

在下载目录打开 Windows PowerShell，将 `ubuntu@your-server` 换成实际 SSH 用户和服务器地址。以下按 ZIP 安装。想保留 Git 历史时改传同版 `.bundle`，两种包任选一种。

```powershell
scp .\ThoughtFlow-0.1.1.zip ubuntu@your-server:
ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:17838:127.0.0.1:17838 ubuntu@your-server
```

保持 SSH 窗口开启。`-L` 把电脑本地端口转到服务器上的同一端口。应用校验 Host 和 Origin，浏览器请按启动链接使用 `127.0.0.1:17838`，避免换成服务器 IP、`localhost` 或普通域名反代。SSH 服务端需要允许本地转发。

### 2. 在 Ubuntu 上安装并自检

在上一步登录的服务器终端执行。首次部署使用 `~/ThoughtFlow` 作为代码目录。若已有同名程序目录，请先查看第 6 步的升级说明。

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv unzip curl
cd "$HOME"
umask 077
unzip -n ThoughtFlow-0.1.1.zip
cd "$HOME/ThoughtFlow"
python3 -m venv .venv
.venv/bin/python -m thoughtflow --version
.venv/bin/python scripts/check_ubuntu.py
```

如果上传了 Git Bundle，安装 `git` 后将解压命令替换为 `git clone "$HOME/ThoughtFlow-0.1.1.bundle" "$HOME/ThoughtFlow"`。其他步骤相同。

自检命令在临时目录启动服务，检查一次性入口、浏览器资源、笔记写入和重启检索。通过后自动清理，正式库不受影响。核心功能只需 Python 标准库与支持 FTS5 的 SQLite。

**可选的示例试用。** 以下第一条仅在空示例库执行一次，后续只运行第二条。将启动窗口打印的完整链接复制到电脑浏览器。体验后按 Ctrl+C 结束，再启动正式服务。

```bash
.venv/bin/python -m thoughtflow --root "$HOME/ThoughtFlowExample" demo
.venv/bin/python -m thoughtflow --root "$HOME/ThoughtFlowExample" serve --no-browser --port 17838
```

### 3. 启动正式库

以下两种方式任选一种。正式库首次启动为空。**前台临时运行**适合试用，SSH 断开后服务可能停止。

```bash
cd "$HOME/ThoughtFlow"
umask 077
.venv/bin/python -m thoughtflow --root "$HOME/ThoughtFlowData" serve --no-browser --port 17838
```

**长期使用推荐用户级 systemd。** 先按 Ctrl+C 停止前台进程。随包的 [服务模板](deploy/ubuntu/thoughtflow.service) 使用上述默认目录。用普通用户登录后运行，`systemctl --user` 前不要加 `sudo`。一次性入口写入当前用户的运行目录，避免进入常规日志。

```bash
cd "$HOME/ThoughtFlow"
install -d -m 700 "$HOME/.config/systemd/user"
install -m 644 deploy/ubuntu/thoughtflow.service "$HOME/.config/systemd/user/thoughtflow.service"
systemctl --user daemon-reload
systemctl --user enable --now thoughtflow.service
systemctl --user is-active thoughtflow.service
curl --noproxy '*' --retry 8 --retry-delay 1 --retry-connrefused -fs http://127.0.0.1:17838/health &&
  cat "$XDG_RUNTIME_DIR/thoughtflow-entry"
```

健康检查应返回含 `ThoughtFlow` 的 JSON，随后显示本次入口。首次启动或重建索引时可稍后重试最后两条命令。复制文件末尾带 `/start?ticket=` 的完整链接到连接隧道的设备，勿转发。若希望退出 SSH 后继续后台整理并随系统开机启动，可执行 `sudo loginctl enable-linger "$(id -un)"`。该设置作用于本用户的 systemd 管理器，已启用过可跳过。

### 4. 日常从电脑或平板访问

- 电脑重连只需重复第 1 步的 `ssh` 命令并保持连接。平板可在支持本地端口转发的 SSH 客户端中设置同样的本地地址和目标地址。
- 同一浏览器仍保留会话时，打开 `http://127.0.0.1:17838/` 即可。**每次服务启动仅签发一个入口。** 会话丢失或换设备时，先保存笔记、结束需收录的讨论，再运行下列命令。等待启动后复制新链接。重启会使旧会话失效并清空未收录的对话。
- SSH 隧道仅用于网页。MCP 仍通过 stdio 在服务端单独启动，`17838` 不是 MCP 端口。

```bash
systemctl --user restart thoughtflow.service
curl --noproxy '*' --retry 8 --retry-delay 1 --retry-connrefused -fs http://127.0.0.1:17838/health &&
  cat "$XDG_RUNTIME_DIR/thoughtflow-entry"
```

若连接失败，先在服务器执行 `curl --noproxy '*' -fsS http://127.0.0.1:17838/health` 检查服务，再在电脑另一个 PowerShell 窗口执行 `curl.exe --noproxy "*" http://127.0.0.1:17838/health`。前者通、后者不通时检查隧道和端口占用。遇到 401 请重新取得会话，403 先核对地址和入口是否已使用。服务未启动时查看 `journalctl --user -u thoughtflow.service -n 40 --no-pager`。用户总线不可用时先直接用该普通用户 SSH 登录，或使用前台模式。

### 5. 在 2 GB 内存下使用

- 先用内置全文检索和本地摘录，按需接已有的 OpenAI 兼容 API。避免同时运行本机大模型、批量 OCR 和多个 Jupyter 内核。网页 Notebook 可以独立运行，无需连接已有的 Jupyter Server。
- 分小批导入。用 `free -h`、`df -h "$HOME"` 和 `du -sh "$HOME/ThoughtFlowData"` 查看资源。版本文件会随修改累积。[V07 验证记录](docs/VERIFICATION.md) 覆盖 50,001 份合成短文本，尚未验证 5 万份混合资料在此配置下的性能。
- 命令行登记原件要求服务器能读取该路径。例如 `.venv/bin/python -m thoughtflow --root "$HOME/ThoughtFlowData" register "$HOME/资料/模型.py" --tag 控制理论`。原件留在原目录，提取内容入库。
- 如需 MCP 或 PDF 扩展，在服务器工程目录执行 `.venv/bin/python -m pip install -r requirements-optional.txt`。中文图片 OCR 可另装 `tesseract-ocr` 和 `tesseract-ocr-chi-sim`。
- 用户服务从可选的 `~/.config/thoughtflow/model.env` 读取模型配置。建议目录权限 700、文件权限 600，每行一个 `变量名=值`。设置 `THOUGHTFLOW_BASE_URL` 和网关要求的 `THOUGHTFLOW_API_KEY`，远端还需 HTTPS 和 `THOUGHTFLOW_ALLOW_REMOTE=1`。这里的 `127.0.0.1` 指向 Ubuntu。配置后重启服务并取新入口。开启前先读 [权限说明](docs/MCP.md)，密钥不要提交到仓库。

### 6. 备份、升级与恢复

在服务器上先结束需要收录的讨论，停止其他 MCP 写入者。前台模式按 Ctrl+C 停服并跳过下面的 `systemctl` 命令。备份含草稿和授权状态，请妥善保管，原件与模型配置另外备份。

```bash
cd "$HOME"
umask 077
systemctl --user stop thoughtflow.service
backup="$HOME/ThoughtFlowData-$(date +%Y%m%d-%H%M%S).tar.gz"
tar -czf "$backup" ThoughtFlowData && tar -tzf "$backup" >/dev/null
systemctl --user start thoughtflow.service
```

确认归档成功后，将备份另存到可靠位置。以下演练沿用同一终端里的 `backup` 变量，在新目录中检查备份，避免覆盖正式库。跨机迁移只复制 `vault` 正本，先处理未收录草稿并在新环境重新授权，详见 [存储与恢复](docs/STORAGE.md)。

```bash
restore=$(mktemp -d "$HOME/tf-restore.XXXXXXXX")
tar -xzf "$backup" -C "$restore" &&
  (cd "$HOME/ThoughtFlow" && .venv/bin/python -m thoughtflow --root "$restore/ThoughtFlowData" check)
```

**升级。** 先备份并停止服务。ZIP 用户保留旧程序目录，用新包在原位置重建 `~/ThoughtFlow` 和虚拟环境。已用 Git 克隆 v0.1.0 的用户，可在干净的旧仓库执行 `git fetch "$HOME/ThoughtFlow-0.1.1.bundle" main` 和 `git merge --ff-only FETCH_HEAD`。随后按第 2 步创建或检查虚拟环境，按第 3 步重新安装服务模板、重读配置并启动。数据始终保留在工程外。

配置依据见 [OpenSSH 本地转发](https://man.openbsd.org/ssh.1)、[Ubuntu 用户后台服务](https://manpages.ubuntu.com/manpages/noble/man1/loginctl.1.html) 和 [systemd 服务输出](https://manpages.ubuntu.com/manpages/noble/man5/systemd.exec.5.html)。

## Windows 本机部署


1. 安装含 SQLite FTS5 的 64 位 Python，建议 3.12。尚未在 Windows 真机验收。Windows 使用标准 Python 安装并保留 `py` 启动器，或确保 `python` 在 PATH 中可用。将压缩包完整解压到可写目录，例如 `D:\Apps\ThoughtFlow`。
2. **先双击 `Example.cmd`**。首次启动自动建立独立示例库并打开浏览器，选“打开对应笔记”。示例禁用继承的模型端点，端口为 17839。关闭时在命令窗口按 Ctrl+C。再次打开会保留上次测试内容。
3. **日常使用双击 `Start.cmd`**。默认使用 `%USERPROFILE%\ThoughtFlowData`，端口为 17838。首页默认空白引导，不自动加入样例。导入个人资料前先确认命令行显示的目录。
4. 服务只监听 `127.0.0.1`。浏览器未自动打开时，复制启动窗口打印的本次入口。此链接只可使用一次，请勿转发。运行期间保留窗口。关闭服务后没有后台进程继续整理。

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

MCP 子进程测试需要装有可选 SDK 的解释器，未安装时该项标记为跳过。前端测试建议 Node.js 24。需要单独重跑容量烟测时，使用 `py -3 scripts/scale.py --count 50001`，只生成临时数据。部署和日常使用不依赖 Node.js。
