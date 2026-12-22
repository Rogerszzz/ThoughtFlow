# Ubuntu 单用户部署与访问

适用于 0.1.4，按 Ubuntu 24.04 LTS、普通 SSH 用户和 2 核 2 GB 规划。首次安装命令见 [README](../README.md)。Windows 仍可独立运行。服务器和电脑各自保存一套数据，上传资料前先确认内容允许离开原设备。

**工作台不验证网页访问者的身份。** 升级前请检查云安全组、代理和端口转发，确保只有你能连接工作台。能连接的人可以读写资料、管理客户端授权、调用已配置的模型。即使应用只监听回环地址，公开的反向代理也会扩大访问范围。本机上的其他用户和进程同样可能访问。

## 首次安装选项

在源码仓库中运行 `./scripts/install.sh --help`。实际运行时可指定本地 Git 提交或标签，省略则发布 HEAD。所有选项都可单独使用。以下命令适合已为普通用户准备好三个独立可写目录的服务器。

```bash
./scripts/install.sh HEAD \
  --install-dir /opt/thoughtflow \
  --data-dir /data/thoughtflow \
  --backup-dir /backup/thoughtflow \
  --port 18080 \
  --keep-releases 3
```

| 安装选项 | 首次安装的默认值 | 保存的字段 |
|---|---|---|
| `--install-dir` | `~/apps/thoughtflow`，包含程序版本、当前与上版链接、数据链接及运维锁 | `INSTALL_DIR` |
| `--data-dir` | 新库用 `~/data/thoughtflow`，已有 0.1.1 库沿用 `~/ThoughtFlowData` | `DATA_DIR` |
| `--backup-dir` | `~/backups/thoughtflow` | `BACKUP_DIR` |
| `--port` | 17838，端口范围 1 到 65535，选择普通用户可绑定的空闲端口 | `PORT` |
| `--keep-releases` | 3，最少 2 个，以保留当前和上一个程序版本 | `KEEP_RELEASES` |

使用普通用户有权限写入的绝对路径或 `~/` 开头的路径。目录允许中文和空格，传参时用双引号包住路径。安装目录写入用户服务配置，不接受双引号、反斜线、美元符号和百分号。程序、正式库、备份、服务配置、Git 源码应各自独立，不要相互嵌套或使用符号链接。数据盘宜使用独立子目录。管理员可以提前创建这些目录并仅授权部署用户，无需以 root 运行安装脚本。

成功后，`~/.config/thoughtflow/deploy.conf` 以 UTF-8 逐行保存五个字段及其值，权限为 600。脚本把它当数据读取，不执行 Shell 命令。请用 `./scripts/status.sh` 查看实际配置。程序每次发布仍以 Git 提交为准。配置文件、原始资料和模型密钥需要另行保管。

**已经安装时**，从 0.1.2 升级可直接运行 `./scripts/deploy.sh HEAD`。脚本沿用已配置的目录和端口。没有配置文件的旧版默认安装会在成功后补写配置。后续不用重复指定路径。再次运行安装命令不会搬迁现有目录。需要迁移已有数据时，先完成 [备份与恢复演练](UPGRADE.md)，单独规划切换，避免手动改写路径和服务文件造成配置不一致。

**更改端口时**，在源码目录执行 `./scripts/deploy.sh HEAD --port 18080`。若只想变更端口，先用 `./scripts/status.sh` 查到当前发布提交，把 HEAD 换成该 SHA。新端口已占用时脚本会在停服前退出。新服务通过健康检查后保存新端口，切换失败会尝试恢复原端口及服务。随后重新建立对应的 SSH 隧道，用新端口打开首页。

## 程序、数据和配置的位置

下表为默认位置。自选安装目录后，将下文的 `~/apps/thoughtflow` 替换为实际安装目录。独立设置的数据和备份路径、监听端口也以 `./scripts/status.sh` 为准。

| 路径 | 用途 |
|---|---|
| `~/workspace/ThoughtFlow/` | 推荐的 Git 源码位置，可放在别处。下文从这里运行运维脚本 |
| `~/apps/thoughtflow/releases/<版本>/` | 由指定提交导出的程序、独立的 `.venv` 和记录提交号的 `.thoughtflow-release.json` |
| `~/apps/thoughtflow/current` 与 `previous` | 分别指向当前和上一次成功运行的程序。首次安装没有上个受管版本 |
| `~/apps/thoughtflow/data` | 指向实际数据根目录。跨版本共用，命令行和 MCP 都使用这个入口 |
| `~/data/thoughtflow/{vault,runtime}` | 新装时的正本和运行数据。接管旧库时继续使用 `~/ThoughtFlowData` |
| `~/.config/systemd/user/thoughtflow.service` | 用户级 [服务模板](../deploy/ubuntu/thoughtflow.service)，由安装脚本管理 |
| `~/.config/thoughtflow/deploy.conf` | 首次安装或兼容旧版升级后保存的目录、端口和保留数量 |
| `~/.config/thoughtflow/model.env` | 用户提供的可选模型配置，更新程序时保留 |
| `~/backups/thoughtflow/` | 归档、同名校验文件和接管前的旧服务模板，单独管理保留期限 |
| `$XDG_RUNTIME_DIR/thoughtflow-entry` | 用户服务启动输出。0.1.3 起最后一行是固定首页地址，旧版本可能包含一次性链接，请勿转发 |

程序和数据目录应当分开。发布目录由脚本管理，放在里面的手写文件会随旧版本清理。服务器使用 Git 管理的提交，不需要在发布目录运行 Git、手动激活虚拟环境或复制 Windows 的虚拟环境。

## 安装前检查

在服务器上直接用日常 SSH 账户登录。只给安装系统包和设置保活的命令加 `sudo`。在克隆的代码仓库根目录运行以下检查，最后一条使用临时目录和随机回环端口。

```bash
python3 --version
git log -1 --oneline
systemctl --user list-units --no-pager --no-legend >/dev/null
free -h
df -h "$HOME"
python3 scripts/check_ubuntu.py
```

- Python 需要 3.12 或更高版本，包含 SQLite FTS5 和 venv。空白库使用标准库即可。使用其他解释器时确认其能执行 `python3 -m venv`。
- 使用已审阅的提交。脚本默认选本地 `HEAD`，也支持本地标签和提交 SHA。它不会自动拉取代码。未提交和未跟踪的文件不会打进发布包。部署脚本自身从工作目录执行，执行前也要核对本地改动。
- 保持所选服务端口空闲，默认 17838。已在运行的标准 ThoughtFlow 用户服务会由脚本管理。其他前台进程、MCP 客户端和导入任务应先退出。先在网页保存并结束需要收录的讨论。
- 程序使用本地文件系统、进程锁和同目录重命名。脚本会检查发布、备份和实际数据路径，遇到意外的符号链接会停下。请给新程序、归档、一个解压副本和索引重建留出空间。

### 已有 0.1.1 的用户

保留原工程 `~/ThoughtFlow` 与现有数据，另克隆到 `~/workspace/ThoughtFlow`。旧服务第一次接管仍执行 `./scripts/install.sh HEAD`。以前在虚拟环境里装过 MCP 或 PDF 的用户应加 `--with-optional`。旧虚拟环境保持原样。

安装脚本识别[旧模板](../deploy/ubuntu/thoughtflow-0.1.1.service)，将其保存在备份目录。已存在的库会先停服备份并在副本上完整重放。新服务启用成功后检查 `./scripts/status.sh` 的数据路径，打开首页并抽查旧笔记和引用。若安装过程中启动失败，脚本尝试还原旧模板和原服务状态。

若未指定数据路径且两处默认数据目录都非空，脚本会暂停自动选择。原有 0.1.1 服务只允许接管原目录。旧模板找不到原库或检测到自定义服务时，脚本会停止。先看 `systemctl --user cat thoughtflow.service` 和各自的 `vault/vault.json`，确认原库和配置，保留独立备份。自定 `--root`、只剩 `vault` 的迁移副本或缺失控制数据库需要按 [存储说明](STORAGE.md) 单独处理。切勿将两套历史直接合并。

### 离线或服务器无法访问 GitHub

在已有完整 Git 仓库的电脑上生成包含本次代码的 Bundle。以下在已合并相应变更的 `main` 上执行，文件放在仓库外。

```powershell
git bundle create ..\ThoughtFlow-transfer.bundle main
scp ..\ThoughtFlow-transfer.bundle ubuntu@your-server:
```

服务器已具备系统依赖时，可以从本地文件克隆。旧版的 0.1.1 包没有新增的运维脚本。

```bash
mkdir -p "$HOME/workspace"
git clone -b main "$HOME/ThoughtFlow-transfer.bundle" "$HOME/workspace/ThoughtFlow"
cd "$HOME/workspace/ThoughtFlow"
./scripts/install.sh HEAD
```

通过 Bundle 克隆的 `origin` 指向文件。需要后续从 GitHub 更新时，在这个克隆里执行 `git remote set-url origin https://github.com/Rogerszzz/ThoughtFlow.git`。纯离线更新可使用 [升级手册](UPGRADE.md) 的本地获取命令。只有 ZIP 时，可以在解压后的工程执行 `python3 scripts/check_ubuntu.py` 或前台试用，发布脚本需要 Git 提交。

## 连接与日常控制

发布包同时包含 `web/` 下的前端资源和 `thoughtflow/` 下的后端程序。[HTTP 服务](../thoughtflow/server.py) 在同一地址提供网页、JavaScript、样式、浏览器计算内核和 `/v2/` 接口。网页在浏览器运行，界面和 API 一起升级或回滚。部署脚本不会安装或改动已有的 Nginx。

在 Windows PowerShell 执行下列命令并保持窗口打开。若选择了 18080，请将下文所有 17838 替换为 18080。平板 SSH 客户端设置相同的本地监听地址、远端目标地址和端口。远端 SSH 服务需要允许本地转发。

```powershell
ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:17838:127.0.0.1:17838 ubuntu@your-server
```

建立隧道后，在本机浏览器打开 `http://127.0.0.1:17838/`。换浏览器、换设备或重启后，隧道可用时直接打开同一地址。旧书签中的 `/start?ticket=…` 已失效，请改存首页。

网页 API 继续检查 Host、Origin、`X-ThoughtFlow` 请求头和 JSON 类型。这些检查用于拒绝错误来源的请求，无法识别访问者。请使用 `127.0.0.1` 和实际服务端口。排查连通性时，可在服务器执行以下命令，无需重启服务。

```bash
curl --noproxy '*' -fsS http://127.0.0.1:17838/health
```

安装脚本启用用户服务。如需注销后继续整理以及开机自动启动用户管理器，可运行 `sudo loginctl enable-linger "$(id -un)"`。该设置作用于这个用户的所有用户服务。暂停服务用 `systemctl --user stop thoughtflow.service`，恢复用 `systemctl --user start thoughtflow.service`。长期停用用 `systemctl --user disable --now thoughtflow.service`，数据与备份继续保留。

## 2 GB 内存下的使用建议

- 先用全文检索与本地摘录，分批导入，观察 `free -h`、`df -h "$HOME"` 和 `du -sh "$HOME/apps/thoughtflow/data/" "$HOME/backups/thoughtflow/"`。Notebook 的网页 Python 在客户端运行。避免同时启动本机大模型、批量 OCR 与多个独立 Jupyter 内核。[短文本测试](VERIFICATION.md) 不覆盖五万份混合文档。
- 服务器要能直接读取命令行登记的原件。在下面这个示例中，原件保留在 `~/资料`。务必明确传入同一个数据路径，避免在其他目录生成空库。

```bash
cd "$HOME/apps/thoughtflow/current"
.venv/bin/python -m thoughtflow --root "$HOME/apps/thoughtflow/data" register "$HOME/资料/模型.py" --tag 控制理论
```

- 首次安装用 `./scripts/install.sh HEAD --with-optional`。以后可在源码仓库运行 `./scripts/deploy.sh HEAD --with-optional` 新增可选依赖。此模式会按版本中的 `requirements-optional.txt` 安装 MCP 和 PDF 包，需可用软件源或配置好离线 wheel。后续升级沿用当前版本的扩展选择。中文图片 OCR 需另装 Tesseract 和相应语言包。
- 多台设备共用一套库时，先部署可选依赖，再按 [Remote MCP](MCP.md) 配置公开来源和客户端授权。工作台必须由网络或代理独立保护。
- 本机 MCP 仍支持 stdio。程序路径填写安装目录下 `current/.venv/bin/python` 的绝对路径，工作目录填安装目录下 `current` 的绝对路径，参数依次为 `-m`、`thoughtflow`、`--root`、数据链接绝对路径、`mcp`。客户端令牌由单独的进程环境传入。每次切换版本或恢复后重新启动客户端。
- 模型可选。运行 `install -d -m 700 "$HOME/.config/thoughtflow"`，用编辑器创建 `model.env` 并设为 600 权限。每行一个变量，按需配置 `THOUGHTFLOW_BASE_URL` 与 `THOUGHTFLOW_API_KEY`。远端调用需要 HTTPS 和 `THOUGHTFLOW_ALLOW_REMOTE=1`。回环地址指向服务器本机。阅读 [权限边界](MCP.md) 后再启用，重启服务使配置生效。

## 常见问题

| 现象 | 先检查 |
|---|---|
| 用户总线不可用 | 直接用同一普通用户 SSH 登录，确认 `systemctl --user list-units` 可执行。避免用 sudo 运行部署脚本 |
| 启动或健康检查失败 | `systemctl --user status thoughtflow.service` 和 `journalctl --user -u thoughtflow.service -n 40 --no-pager`。再检查 17838 占用、数据链接和可用磁盘 |
| 服务器能打开，电脑不能打开 | 在电脑另一 PowerShell 窗口运行 `curl.exe --noproxy "*" http://127.0.0.1:17838/health`，核对隧道、SSH 转发策略及端口冲突 |
| 仍提示需要一次性链接 | 用 `./scripts/status.sh` 确认运行版本已更新到 0.1.3，核实转发目标端口，直接打开根路径 `/` |
| 403 | 核对实际端口、Host 和 Origin，优先用上面的 SSH 隧道复测。无需获取新链接 |
| 需要隔离示例 | 在源码目录用 `python3 -m thoughtflow --root "$HOME/ThoughtFlowExample" demo` 初始化一次空示例库，再执行 `python3 -m thoughtflow --root "$HOME/ThoughtFlowExample" serve --no-browser --port 17839`，另开相同端口的 SSH 隧道 |

相关操作依据见 [OpenSSH 本地转发](https://man.openbsd.org/ssh.1)、[Ubuntu 用户后台服务](https://manpages.ubuntu.com/manpages/noble/man1/loginctl.1.html) 和 [systemd 服务输出](https://manpages.ubuntu.com/manpages/noble/man5/systemd.exec.5.html)。实现和实测范围见 [D11 至 D13](../DECISIONS.md) 与 [V08 至 V10](VERIFICATION.md)。
