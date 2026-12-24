# ThoughtFlow 0.2

个人知识库 · `0.2.0-dev` · 本机单人开发版

在 VS Code 里写 Markdown，回到网页用图谱复习、用 Vditor 编辑公式，也可以选中一段笔记向 AI 提问。两端使用同一个 `knowledge/` 目录。不开启 AI 也能写作、搜索和浏览图谱。

## 先试示例

安装 Python 3.12（含 SQLite FTS5）、Node.js 20+ 和 npm。首次启动需要联网安装锁定的依赖。以后通过同一入口启动即可，前端源码变化后会自动重建。

| 用途 | Windows 双击 | Linux / macOS | 默认目录 | 本机网页 |
| --- | --- | --- | --- | --- |
| 体验 19 篇运动控制笔记 | [Example.cmd](Example.cmd) | `./example.sh` | `~/ThoughtFlow-02-example` | [示例库](http://127.0.0.1:17840/) |
| 前台运行个人库 | [Start.cmd](Start.cmd) | `./start.sh --local` | `~/ThoughtFlow-02` | [个人库](http://127.0.0.1:17839/) |

启动器在工程下的 `.venv-02` 安装 Python 依赖，在 `workspace-ui/dist/` 构建本地资源。它只在首次启动时初始化新目录。示例库与个人库相互独立，重启不会重置已写内容。退出服务用 Ctrl+C。

**已有前一阶段的 0.2 工作区**可以直接指定原目录。请在仓库根目录运行。Windows 也可用 `py -3` 替换 `python`。

```sh
python scripts/start.py --root "$HOME/ThoughtFlow-02-test"
```

**首次扫描会补写缺失的 YAML 笔记 ID。** 先用普通 Markdown 副本验证。不要把旧版历史目录作为工作目录。当前只提供本机回环访问。

## Linux 常驻运行

在已检出的 Git 仓库里，使用能访问 systemd 用户管理器的普通用户运行 `./install.sh`。安装前先看[用户服务与升级](docs/SERVICE.md)。默认工作区为 `~/data/thoughtflow-02`。希望继续使用前台个人库时，停止前台进程并在首次安装时指定 `./install.sh --data-dir "$HOME/ThoughtFlow-02"`。

安装后，`./start.sh`、`./stop.sh` 和 `./status.sh` 管理用户服务。`./backup.sh` 创建离线副本，`./upgrade.sh` 按需获取并验证新版，`./rollback.sh` 恢复上一版应用。每日备份可选，默认关闭。成功备份、升级或回滚后自动清理旧版本和过期副本。用 `./cleanup.sh` 预览，详见[保留规则](docs/SERVICE.md#本地自动清理)。提交代码不会触发部署。

## 能做什么

- 首页展示知识图谱、研究方向和最近阅读。支持拖动、缩放、节点跳转、局部关系和反向链接。未配置导师时按真实链接推荐。
- 用网页或 VS Code 新建、修改和移动文件。编辑器支持公式、双链、源码预览、差异对照和手动合并。重名或改名引起的待核对项可在「链接检查」中查看。
- 「AI 导师」可以管理多个兼容模型、手动分析、查看历史或启用每日计划。点击笔记中的「问 AI」可基于全文或选文连续提问。启用前请核对发送范围。模型不直接改写笔记。

## 使用与开发

| 想做的事 | 从这里开始 |
| --- | --- |
| 按步骤学习、试写公式、模拟模型问答 | [示例演练](docs/B01.md) · [示例文件](examples/README.md) |
| 安装、选目录、使用命令行 | [本机启动](docs/DEPLOYMENT.md) · [网页与 VS Code](docs/WORKSPACE.md) |
| 模型、来源、调度、失败处理 | [AI 导师](docs/MENTOR.md) |
| 查看文件格式、备份、恢复与升级 | [存储约定](docs/STORAGE.md) · [升级和恢复](docs/UPGRADE.md) |
| 理解代码、接口、测试和范围 | [架构决定](DECISIONS.md) · [验收](docs/VERIFICATION.md) · [路线图](docs/ROADMAP.md) |
| 了解外部 AI 的接入范围 | [MCP 兼容边界](docs/MCP.md) |

当前版本不提供公网访问、站内执行 Notebook、外部 MCP 写入或 0.1 整库自动迁移。测试环境与实机限制见验收说明。
