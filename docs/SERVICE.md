# ThoughtFlow 0.2 · Ubuntu 用户服务

适合在单人 Linux 主机上常驻运行。使用当前用户的 systemd，不修改系统级服务、Nginx、SSH、防火墙和旧版 `thoughtflow.service`。应用只监听 `127.0.0.1`，没有网页登录。请勿直接开放公网访问。

第一次试用请先看[前台启动](DEPLOYMENT.md)。下面的命令会在**执行命令的主机**安装并启用用户服务。GitHub 上的提交不会主动部署或触发更新。

## 首次安装

使用日常运行笔记的普通用户，确认 `systemctl --user status` 可以访问该用户的服务管理器。需要 Git、Python 3.12+（venv、pip、SQLite FTS5）、Node.js 20+、npm 和安装依赖所需的网络。若要退出登录后继续运行，管理员可以按需为该用户配置 linger。安装器不调整登录策略。

在能访问仓库的机器上选择一个新的检出目录。

```sh
git clone --branch develop/0.2 https://github.com/Rogerszzz/ThoughtFlow.git ThoughtFlow-source
cd ThoughtFlow-source
./install.sh
./status.sh
```

新安装默认使用下表中的目录。已有前台 **0.2 个人库**时，请先停止前台进程，保存页面草稿和外部编辑，在首次安装时改用 `./install.sh --data-dir "$HOME/ThoughtFlow-02"`。传入包含 `knowledge/` 的根目录。示例库、0.1 数据目录、非空的普通资料目录均不能直接接管。

| 内容 | 默认位置 | 创建时覆盖 |
| --- | --- | --- |
| 应用、版本和切换记录 | `~/.local/share/thoughtflow-02` | `--install-dir` |
| 工作区 | `~/data/thoughtflow-02` | `--data-dir` |
| 完整离线备份和临时校验副本 | `~/backup/thoughtflow-02` | `--backup-dir` |
| 配置与操作锁 | `~/.config/thoughtflow-02` | 跟随 `XDG_CONFIG_HOME` |
| 本机入口 | [127.0.0.1:17839](http://127.0.0.1:17839/) | `--port` |

源码检出、安装、工作区、备份和配置目录需要彼此独立。保留源码检出目录供后续获取提交。首次安装从已提交的 HEAD 构建，要求跟踪文件没有未提交修改。它先检查现有用户服务、目录和端口，准备独立版本，初始化或核对工作区，完成备份和副本预检，再安装 `thoughtflow-02.service`、启动、检查健康并启用。重复执行相同安装只查看状态。已有实例时不接受直接更改安装目录或端口。

## 日常命令

在原始检出目录执行。每个 Linux 用户可管理一个 0.2 实例。

| 命令 | 实际行为 |
| --- | --- |
| `./install.sh` | 第一次安装并启动 |
| `./start.sh` | 安装后无参数启动用户服务，等待就绪 |
| `./stop.sh` | 停止服务，保留开机或登录启动设置 |
| `./status.sh` | 查看进程、当前及上一版提交、本机地址、目录和每日备份设置 |
| `./backup.sh` | 立即创建并校验离线副本，恢复原启停状态 |
| `./upgrade.sh` | 获取 `origin` 的 `develop/0.2` 最新提交，按下述流程切换 |
| `./rollback.sh` | 切回上一版程序，或恢复中断前的版本和启停状态 |

未安装用户服务时，`./start.sh` 仍直接在前台运行。安装后可用 `./start.sh --local --port 17842 --root "$HOME/TF-lab"` 临时启动另一个工作区。传入前台参数时始终走前台启动器。请勿对同一工作区并发运行多个写入进程。

可选的 `~/.config/thoughtflow-02/model.env` 支持 [AI 导师](MENTOR.md) 的 `THOUGHTFLOW_BASE_URL` 和 `THOUGHTFLOW_API_KEY`，各用一行 `名称=值`。文件仅供本用户读取，权限设为 `0600`。只填信任的配置。修改后停服再启动生效。不要把真实凭据放入 Git。备份和升级都会重启原先在运行的服务，网页临时输入的密钥会丢失。

## 程序升级

日常更新前，保存草稿，结束正在执行的分析，暂停外部写入。预留新版本、一个完整备份和另一个临时工作区所需的磁盘空间。

1. 取得提交。默认更新只获取远端分支，不改当前检出或本地修改。`./upgrade.sh --local` 使用已提交且干净的 HEAD。`./upgrade.sh --commit <完整提交号>` 固定到本地已获取、支持此安装器的 0.2 提交。仅运行你信任的代码。
2. 在 `releases/<提交号>/` 准备独立的 Python 环境及前端资源。相同提交可复用。构建期间旧版仍在运行。目标与当前一致则直接结束。
3. 记录当前版本、上一版和启停状态。停止运行中的服务。用当前版本制作完整工作区备份，再用候选版本复制到临时目录，验证历史和库号、扫描笔记、检查前端及导师配置。预检不轮询、不派发 AI 任务。
4. 通过原子替换 `current` 符号链接切换应用，`previous` 指向切换前版本。原来在运行就重新启动并等待就绪。原来已停止则保持停止，下一次启动时检查 HTTP 就绪状态。
5. 就绪检查请求 `GET /healthz`，除 HTTP 状态外，核对响应进程号、systemd 主进程与实际版本目录。扫描异常返回 503，接口不包含笔记内容和目录。等待上限约 90 秒。

构建失败不会停止旧服务。备份、预检或新版本启动失败时，程序尝试恢复旧链接和原启停状态，命令返回失败。若机器掉电或恢复也失败，保留 `.switch.json` 记录。先核实目录和日志，修复问题后执行 `./rollback.sh`。有未完成的维护记录时，其他切换操作会被阻止。

正常回滚会先备份最新数据，再让上一版验证副本。**程序回滚始终使用当前工作区，保留升级后的新笔记。** 仅支持兼容 `thoughtflow/workspace-0.2` 的版本。没有跨格式迁移，也没有自动覆盖式数据还原。源代码检出中的运维脚本需按需单独更新，应用更新不会执行 `git pull`。

## 备份与数据恢复

备份会短暂停服。耗时取决于正文和历史总量。副本保留库号、笔记历史、最近阅读和可用的导师记录，暂停副本中的定时分析，重建检索索引。若源库已停止，备份完成后仍停止。

```sh
./backup.sh
./backup.sh --daily 03:30
systemctl --user list-timers thoughtflow-02-backup.timer
./backup.sh --disable-daily
```

每日备份默认关闭，使用北京时间。开启后由 `thoughtflow-02-backup.timer` 触发一次性备份服务。用户管理器重新启动时可以补执行错过的计划。建议错开 AI 分析时段。并发运维操作使用同一把锁，有冲突会拒绝后来的操作。定时器只备份，不更新软件。

备份名包含 UTC 时间、操作原因及来源提交前缀。旧版本和备份均不会自动清理。请监控磁盘空间并另存重要副本。不要手工修改 `current`、`previous` 和对应的版本内容。

恢复数据时先参照[恢复演练](UPGRADE.md)，将所选备份复制到全新目录，用独立端口核对笔记，保留原数据。示例中的备份目录名应替换为上次备份的实际输出。

```sh
app="$HOME/.local/share/thoughtflow-02/current"
"$app/.venv-02/bin/python" "$app/scripts/copy_workspace.py" \
  "$HOME/backup/thoughtflow-02/备份目录名" "$HOME/TF-restore-test"
./start.sh --local --root "$HOME/TF-restore-test" --port 17842
```

## 排查

```sh
systemctl --user status thoughtflow-02.service
journalctl --user -u thoughtflow-02.service -n 60 --no-pager
journalctl --user -u thoughtflow-02-backup.service -n 30 --no-pager
```

遇到同名自定义服务、覆盖配置、异常的符号链接、工作区 ID 不一致或端口冲突，先确认当前用户、实际目录和服务来源。不要删除库标记或用旧版运维脚本覆盖安装。自动化实测范围见[验证说明](VERIFICATION.md)。
