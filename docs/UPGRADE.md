# 0.2 升级、备份与恢复

## 已安装 Linux 用户服务

运行 [用户服务指南](SERVICE.md) 中的 `./backup.sh`、`./upgrade.sh` 或 `./rollback.sh`。升级与回滚各自会先备份一次。程序版本和数据恢复分别控制。更新到提供清理功能的版本时，请同时更新原 Git 检出中的运维脚本。成功维护后自动执行[本地保留规则](SERVICE.md#本地自动清理)。可先用 `./cleanup.sh` 预览已有版本和备份。下文的手工更新流程适用于前台启动器。

## 从较早的 0.2 开发提交升级

停止服务和监听，先保存浏览器草稿与 VS Code 改动。保留当前版本及原始数据目录。较早 0.2 创建的 `.thoughtflow-workspace.json` 和 `nt_` ID 仍受支持。更新源码后将启动器的 `--root` 指向原工作区，避免选成另一个空目录。需要重装前端依赖时执行 `python scripts/start.py --prepare-only --rebuild`。

## 从 0.1 或浏览器预览开始

[0.1.4 源码及运维文档](https://github.com/Rogerszzz/ThoughtFlow/tree/acee302a5ab929892bcbb402b5a666034b0f2d23)可在 Git 提交历史中查阅。0.2 不直接接管 0.1 历史库或授权。若只需正文，使用旧工作台导出普通 Markdown，先在新库的 `knowledge/` 下复制少量文档，核对标题、双链和附件。不要复制 `vault/notes/` 的历史版本树。导入正文不会自动迁移历史、权限、Notebook 输出、引用审核或聊天记录。浏览器示例也需先导出文件。保留旧库，禁止在同一根目录交替运行两代程序。

## 离线备份和还原演练

停掉所有写入者，包括网页服务、命令行监听和外部编辑器。在工程根目录、带 0.2 依赖的 Python 环境执行。每次使用不同的空闲目标路径。目标目录必须尚不存在。

```sh
python scripts/copy_workspace.py "$HOME/ThoughtFlow-02" "$HOME/TF-backup-01"
python scripts/copy_workspace.py "$HOME/TF-backup-01" "$HOME/TF-restore-01"
python -m thoughtflow --root "$HOME/TF-restore-01" workspace check
python -m thoughtflow --root "$HOME/TF-restore-01" workspace scan
python scripts/start.py --root "$HOME/TF-restore-01"
```

[复制工具](../scripts/copy_workspace.py)复制正文、完整历史、库标记、最近阅读、示例标记、审核记录、个人记忆及可用的导师配置和分析记录。它不复制 MCP 客户端授权、进程密钥、锁、临时索引或部署配置。副本会重建检索索引并校验历史，定时计划自动暂停。目录里存在链接或特殊文件时可能拒绝复制，请先核对。演示库的副本也需要用 `--example` 打开。

首次扫描会包含停机期间新写的文档。对照原库数量、抽查正文、公式和引用，确认恢复前保留原目录。测试失败时继续使用原数据和原版本。不要用旧版云端回滚脚本覆盖 0.2。

## 带审核数据的版本

较早的 0.2 工作区在新版工作台第一次启动时创建审核数据库。首次接入请从「草稿审核 → 连接 AI」签发新令牌。常规升级保留原工作区内的客户端配置。独立恢复副本需要重新授权。

回到不支持审核的旧程序时，库里的审核文件仍在，但旧程序无法查看或处理，也可能在备份时遗漏。请保留切换前的完整备份。使用更新过的源码检出执行手动备份和升级。该版本的管理脚本会在当前程序缺少审核模块时调用新版复制工具。旧版自带的定时任务仍会运行旧脚本，恢复支持审核的版本前请单独备份。
