# 本机存储、备份与恢复

本版采用试验读写格式 `thoughtflow/1`。设计输入 [S03](baseline/03-个人知识资产存储规范.md) 中的 `zy-vault/1` 是后续长期格式草案。两者没有自动转换器。遇到其他格式时程序会拒绝写入。

## 数据边界

| 位置 | 保存的内容 | 迁移和备份 |
|---|---|---|
| 安装目录 | Python 服务、网页、示例和测试 | 可重新解压或从 Git 克隆，程序拒绝将数据目录建在其中 |
| 原件目录 | 本人原始文件 | 仅读取，分开备份。CLI 登记保留本机路径映射，浏览器选取不保留路径 |
| 数据目录下的 `vault` | `vault.json` 库号与格式，`commits` 有序清单，各类对象的版本文件 | 正本，迁移须完整复制。内含个人文字、提取文本、图片、实验和正式关系 |
| `runtime/index.sqlite` | SQLite FTS5、版本与摘要投影 | 可重建。先停服务，缺失后启动会重建。校验命令会完整重放 |
| `runtime/control.sqlite` | 设置、任务、回执、未采纳的草稿、原件路径、客户端和授权 | 仅本机运维备份可包含。跨环境移动只复制正本时会丢失草稿与运行设置，应先处理草稿，重新配置授权 |
| 进程内存 | 站内对话暂存、当前浏览器会话和一次性入口 | 重启不保留。重要讨论应先结束并收录。模型密钥由进程环境提供 |

Ubuntu 托管安装将固定的 `~/apps/thoughtflow/data` 链接至新库 `~/data/thoughtflow` 或接管的 `~/ThoughtFlowData`。CLI 和 MCP 需要传入同一 `--root`。程序回滚保留当前数据。备份包含本机授权和草稿，正式恢复会保留替换前的完整目录，详见 [升级与恢复](UPGRADE.md)。

Windows 数据目录默认为 `%USERPROFILE%\ThoughtFlowData`，示例使用 `%USERPROFILE%\ThoughtFlowExample`。工作和个人使用不同的数据根目录与客户端令牌。相同操作系统用户有读取本地文件的能力。程序没有提供独立的系统账户隔离或静态加密。

## 对象和引用

1. 对象 ID 不随标题改变。`notes/nt_…/000001-….md` 的文件头为一行 JSON 元数据，两侧以 `---` 分隔，正文为 UTF-8。Notebook 通过 `metadata.thoughtflow_asset` 保存受管信息。网页导出的是可继续编辑的普通笔记。
2. 讨论在 `stages`，独立分析在 `analyses`，知识点在 `concepts`，关系在 `edges`，自评在 `reviews`，实验在 `runs`，结论在 `cards`。均为 UTF-8 JSON。关系记录含两端 ID、方向、类型、理由、所有者、引用与决定状态。语境由知识点的 `parent` 记录。同一概念在两篇笔记中暂为两个独立对象。
3. 引用包含对象 ID、整数版本、定位和逐字引文。Markdown 和阶段材料按原始行号，Notebook 按单元序号及 ID，资料按提取器给出的页、幻灯片或单元格。校验会重新读取该版本。实验另有代码摘要和参数。本人在网页确认操作，程序不会自动判定学习成效。
4. 首次保存使用版本 1，修改须提交读到的基础版本。旧版本一直可查。卡片修订追加变更原因，导出会标出已有新版本的来源。到达来源详情后可选择回到当前版。图谱只画确认且证据仍有效的线。近期总览上限为 160 个知识点、300 条关系，网络图最多画 18 个相连点。
5. 单写入者事务内先写版本文件，再原子替换一份提交清单，最后提交 SQLite。清单含库号、前一个摘要和每个文件的 SHA-256。清单后中断可重放，清单前中断可能留下一份未引用文件。不会自动清理这些文件。哈希用于发现意外损坏，不提供防恶意篡改的数字签名。物理掉电与磁盘故障恢复尚未验收。

## 在另一目录中验证备份

退出工作台、MCP 和登记命令。保留旧目录。在工程根目录运行 PowerShell，以下操作会拒绝已存在的目标目录。使用实际的数据路径和 Python 解释器。

```powershell
$old = Join-Path $HOME 'ThoughtFlowData'
$new = Join-Path $HOME 'ThoughtFlowRestoreTest'
if (Test-Path $new) { throw '请使用新的演练目录' }
py -3 -m thoughtflow --root "$old" check
if ($LASTEXITCODE -ne 0) { throw '请检查原始库' }
New-Item -ItemType Directory -Path $new | Out-Null
Copy-Item -LiteralPath (Join-Path $old 'vault') -Destination $new -Recurse -Force
py -3 -m thoughtflow --root "$new" check
```

两次输出的库号、对象数、版本数和引用数应一致。在新目录启动工作台，抽查一条已确认的关系、旧引文和一个 Notebook。机器相关路径映射、令牌与原件需另行处理。校验失败时保留现状并从完整副本恢复，切勿改写原始清单或手工覆盖历史文件。运行目录与库号不匹配时程序拒绝继承旧授权。

## 用 Git 管理个人知识

只在确认适用的私有环境里，对 `vault` 单独初始化 Git。程序不自动执行 Git 命令。库内的 `.gitattributes` 禁止换行转换，以免改变 SHA-256。提交前关停写入者并检查差异。只对一个写入端做快照，不支持多台设备同时改写同一条提交链。外部写作请编辑导出副本再导入，暂时会得到新笔记。源代码仓、运行目录、API 密钥和原件目录均与这个私有 Git 库分开。
