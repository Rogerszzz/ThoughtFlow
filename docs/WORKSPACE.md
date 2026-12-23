# ThoughtFlow 0.2 · 在 VS Code 里写笔记

此开发分支先打通实体 Markdown、版本记录、检索和链接图谱。运行在本机，命令不启动网页、模型或外部服务。请用独立目录和笔记副本，扫描会为缺少 ID 的文件补写 YAML 文件头。0.1.4 已有库、已有授权和预览数据暂不迁入。

## 试一次从新建到改名

在工程根目录使用 Python 3.12 和带 FTS5 的 SQLite。建议使用独立虚拟环境。以下命令适用于 Bash 和 PowerShell，Windows 也可以把 `python` 换成 `py -3.12`。

```sh
python -m pip install -r requirements-workspace.txt
python -m thoughtflow --root "$HOME/ThoughtFlow-02-test" workspace init
python -m thoughtflow --root "$HOME/ThoughtFlow-02-test" workspace watch
```

`init` 只执行一次。`--root` 必须显式传入，选程序目录之外的新目录或空目录。`watch` 在前台运行，按 Ctrl+C 退出。也可以停掉监听后手动执行 `workspace scan`。

1. 用 VS Code 打开 `init` 输出的 `knowledge` 目录。新建 `输入整形.md`，写下“固有频率估计偏差对抑振效果的影响”。保存后等待监听器输出 `written_ids` 为 1。
2. 新建 `四阶 S 形轨迹.md`，写入 `参见 [[输入整形]]`。在第二个终端里运行下面的检索和图谱命令。能看到两个节点、一条从轨迹指向输入整形的边。
3. 移动并改名为 `系统动力学/输入整形技术.md`。再次查看图谱。目标 ID 不变，`issues` 中有一条 `moved` 建议。把 `四阶 S 形轨迹.md` 中的 `[[输入整形]]` 改为 `[[输入整形技术]]`，保存后建议消失。
4. 删除这条引用。两篇笔记仍可搜索，图谱中这条边消失。停止监听后修改一篇，再启动监听，第一次扫描会识别离线变化。

```sh
python -m thoughtflow --root "$HOME/ThoughtFlow-02-test" workspace search "固有频率"
python -m thoughtflow --root "$HOME/ThoughtFlow-02-test" workspace graph
```

命令以 JSON 输出最近一次成功扫描的结果。使用远程编辑器时，程序和 VS Code 需要能看见同一目录。程序不会把其他电脑的笔记自动上传。

## 磁盘文件与索引

| 目录 | 用途 |
| --- | --- |
| `knowledge/` | 日常编辑的 UTF-8 Markdown。支持子目录和不含任何链接的笔记 |
| `vault/` | 沿用原有版本文件和提交清单。由系统追加，禁止手工修改 |
| `runtime/` | 原有 SQLite 检索索引和可通过 `workspace scan` 重建的 `workspace-graph.json` |
| `.thoughtflow-workspace.json` | 记录工作区格式和关联的历史库 ID，防止误用已有库 |

- 笔记 ID 形如 `nt_` 加 32 位小写十六进制字符。文件名用作检索标题。新文件首次纳入时只补顶层 `id`，保留 UTF-8 BOM、注释、已有字段、换行和正文。修改正文或路径都会产生新版本，内容与路径不变时不会新增版本。删除工作文件只移出当前图谱和工作区检索，历史仍可查。
- 仅扫描 `knowledge/` 内不超过 16 MiB 的普通 `.md`。跳过点号开头的文件和目录、链接、`node_modules`、`__pycache__`、`vault`、`runtime` 和形似 `000001-abcdef012345.md` 的历史文件。硬链接、无效文件头、重复 ID、原路径丢失已登记 ID 会阻止本次扫描。复制笔记用于创建新内容时，只移除**新副本**文件头中的 `id`。
- `watch` 默认每秒轮询一次文件元数据，可用 `--interval 2` 调节。连续两次结果一致才处理变化。监听期间缓存未变文件的解析结果，发生变化时重算链接图。冷启动扫描所有文件。扫描错误会报告并重试，排除故障前查询保留上次成功的结果。索引版本与提交记录不一致时，先重新扫描。
- 在可信的个人测试目录中使用，只运行一个写入进程。写入前复核磁盘内容和文件信息，通过同目录临时文件替换。外部编辑器不共享进程锁，最后一次检查和替换之间仍有短暂竞争窗口。文件替换与历史提交分开完成。中断时部分文件可能已经写入，重新扫描可根据永久 ID 和内容恢复索引。请保留整个测试目录的备份。

## 链接解析

| Markdown 原文 | 解析方法 |
| --- | --- |
| `[[输入整形]]`、`[[输入整形#原理\|概述]]` | 按全库唯一的文件名匹配 |
| `[[系统动力学/输入整形技术]]` | 按工作目录下的路径匹配 |
| `[原文](../系统动力学/输入整形技术.md#原理)` | 按引用所在文件的相对路径匹配 |

`nodes` 包括独立笔记。`edges` 按永久 ID 保存有向边，重复指向同一目标只计一次。按 `target` 筛选即可获得反向链接。图片、外链、行内代码、围栏代码和常见的美元符号公式不产生笔记连线。这张图独立于 0.1 的人工审核概念关系。

`issues` 中的 `missing` 表示未找到目标，`ambiguous` 列出重名或旧路径复用造成的多个候选，二者均不连线。历史路径能唯一定位时保留关联并给出 `moved` 目标建议。`suggested` 仅表示新目标，调整引用时保留原有小标题和别名。当前不会批量改写其他笔记。

## 编辑接口与验证

`thoughtflow.workspace.sync.Workspace` 提供本地 Python 接口。单写入进程调用 `scan()` 后，从 `graph()["nodes"]` 取笔记 ID。`read_note(id)` 返回路径、版本和使用 LF 的正文。`save_note(id, base=rev, body=text)` 校验基础版本、磁盘摘要与 ID，保存到同一个文件并更新图谱。文件头不参与正文编辑。混合换行的笔记允许逐行改字，增删行需先在外部编辑器完成。遇到状态码 409，调用方应保留草稿，刷新后对照差异。

```sh
python -m unittest discover -s tests -p "test_workspace.py" -v
```

后续将接入 Vditor、网页冲突对照和引用修复确认，再处理图谱交互、导师及定时分析。旧库迁移和五万篇笔记的资源占用尚未验收。
