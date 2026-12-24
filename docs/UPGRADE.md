# 0.2 升级、备份与恢复

## 已安装 Linux 用户服务

运行 [用户服务指南](SERVICE.md) 中的 `./backup.sh`、`./upgrade.sh` 或 `./rollback.sh`。升级与回滚各自会先备份一次。程序版本和数据恢复分别控制。更新到提供清理功能的版本时，请同时更新原 Git 检出中的运维脚本。成功维护后自动执行[本地保留规则](SERVICE.md#本地自动清理)。可先用 `./cleanup.sh` 预览已有版本和备份。下文的手工更新流程适用于前台启动器。

跨越旧存储边界时必须先把管理脚本更新至这个分支版本，再从更新后的检出运行 `./upgrade.sh`。安装器先做正常升级备份，在临时库试迁移，成功后再在同一备份根目录制作一份 `migration-<原备份名>` 的独立备份并转换原库。迁移副本不参与自动清理，请保留足够磁盘空间。维护失败恢复时会一并还原原有格式标记。若要在已有旧库上首次安装用户服务，请先按下一节离线迁移。

## 从较早的 0.2 开发提交升级

先保存浏览器草稿和 VS Code 改动，停止旧服务及所有写入进程。核对根目录 `.thoughtflow-workspace.json`。格式已经是 `thoughtflow/workspace-0.2-files` 时直接启动。若为 `thoughtflow/workspace-0.2`，先在新代码目录用 Python 3.12+ 准备依赖，然后运行迁移。示例命令使用 Linux 默认路径，Windows 可把解释器改为 `.\.venv-02\Scripts\python.exe` 并替换成实际路径。

```sh
python scripts/start.py --prepare-only --rebuild
.venv-02/bin/python scripts/migrate_workspace.py "$HOME/ThoughtFlow-02" "$HOME/TF-pre-files-01"
.venv-02/bin/python -m thoughtflow --root "$HOME/ThoughtFlow-02" workspace check
python scripts/start.py --root "$HOME/ThoughtFlow-02"
```

[迁移程序](../scripts/migrate_workspace.py)要求目标尚不存在，先复制原工作区的正文、完整旧 vault、最近阅读、审核数据、记忆和导师记录。副本去除接入凭据并暂停定时分析。它只读取各笔记最后的旧文件头以保留路径别名，最后原子切换工作区格式标记。备份失败不会切换格式。保留原库的旧历史、旧索引和提交清单，不再写入或依赖它们。首次同步后检查异常列表、改名引用和待审草稿。旧的笔记版本号已换成与路径和摘要绑定的校验值，旧草稿可能要求再次核对。

同格式的程序可正常回滚。**从文件库退回历史库程序需要单独还原迁移前备份。** 先另行备份当前库，把迁移副本用复制工具恢复到新目录，再用旧程序打开该副本并核对数据。这样会回到迁移时点，迁移后的编辑要另行合并。不要在原库手改标记，也不要以旧脚本强行启动新版文件库。

## 从 0.1 或浏览器预览开始

[0.1.4 源码及运维文档](https://github.com/Rogerszzz/ThoughtFlow/tree/acee302a5ab929892bcbb402b5a666034b0f2d23)可在 Git 提交历史中查阅。0.2 不直接接管 0.1 历史库或授权。若只需正文，使用旧工作台导出普通 Markdown，先在新库的 `knowledge/` 下复制少量文档，核对标题、双链和附件。不要复制 `vault/notes/` 的历史版本树。导入正文不会自动迁移历史、权限、Notebook 输出、引用审核或聊天记录。浏览器示例也需先导出文件。保留旧库，禁止在同一根目录交替运行两代程序。

## 离线备份和还原演练

停掉所有写入者，包括网页服务、命令行维护程序和外部编辑器。在工程根目录、带 0.2 依赖的 Python 环境执行。每次使用不同的空闲目标路径。目标目录必须尚不存在。

```sh
python scripts/copy_workspace.py "$HOME/ThoughtFlow-02" "$HOME/TF-backup-01"
python scripts/copy_workspace.py "$HOME/TF-backup-01" "$HOME/TF-restore-01"
python -m thoughtflow --root "$HOME/TF-restore-01" workspace check
python -m thoughtflow --root "$HOME/TF-restore-01" workspace scan
python scripts/start.py --root "$HOME/TF-restore-01"
```

[复制工具](../scripts/copy_workspace.py)复制正文、文件身份和旧路径、库标记、最近阅读、示例标记、审核记录、个人记忆及可用的导师配置和分析记录。它不复制 MCP 客户端授权、进程密钥、锁、临时索引或部署配置。新版备份跳过旧版本树和派生索引，打开恢复副本时再建立检索和图谱。两类定时计划自动暂停，AI 建边需重新授权。目录里存在链接或特殊文件时可能拒绝复制，请先核对。演示库的副本也需要用 `--example` 打开。

首次扫描会包含停机期间新写的文档。对照原库数量、抽查正文、公式和引用，确认恢复前保留原目录。测试失败时继续使用原数据和原版本。不要用旧版云端回滚脚本覆盖 0.2。

## 带审核数据的版本

较早的 0.2 工作区在新版工作台第一次启动时创建审核数据库。首次接入请从「草稿审核 → 连接 AI」签发新令牌。常规升级保留原工作区内的客户端配置。独立恢复副本需要重新授权。


## 远程入口与授权

正常切换兼容的程序版本会继续使用原工作区的远程配置和有效授权。回滚到没有远程功能的程序时，独立上游不会启动，代理可能返回 502。回滚不会自动删除原有凭据或停用独立的 OpenAI 隧道。若要永久关停，请先按[接入说明](REMOTE_MCP.md)撤销旧授权。

备份和恢复副本不带远程入口配置、OAuth 数据库、独立令牌配置、外部代理或隧道凭据。使用新目录恢复时，请先在本机检查数据，之后单独配置可信回调并重新授权。
