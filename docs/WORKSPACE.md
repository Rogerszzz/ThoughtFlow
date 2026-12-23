# ThoughtFlow 0.2 · 网页和 VS Code 共用实体笔记

新版首页、Vditor、全文检索与目录监听使用同一套本地工作区。请先用独立目录和笔记副本试验。首次扫描会给缺少 ID 的笔记补写 YAML 文件头。此分支不自动接管 0.1.4 的数据，也不导入旧预览保存在浏览器中的示例。

## 本机启动

在 `develop/0.2` 工程根目录使用 Python 3.12、带 FTS5 的 SQLite 和 Node.js 20+。建议使用独立的 Python 虚拟环境。以下命令适用于 Bash 和 PowerShell，Windows 也可以把 `python` 换成 `py -3.12`。

```sh
python -m pip install -r requirements-workspace.txt
npm --prefix workspace-ui ci
npm --prefix workspace-ui run build
python -m thoughtflow --root "$HOME/ThoughtFlow-02-test" workspace init
python -m thoughtflow --root "$HOME/ThoughtFlow-02-test" workspace serve
```

- `init` 只运行一次。已有上一阶段的 0.2 工作区时，跳过这一步，沿用它的 `--root`。新建时使用程序目录之外的新目录或空目录。不要指定 0.1 的库。
- 再次使用只需最后一行。默认打开 [本机首页](http://127.0.0.1:17839/)，可以加 `--no-browser` 或 `--port 17840`。此命令只监听本机回环地址，不启动旧工作台、AI、Notebook 或 MCP。只在可信的单人环境使用，不要转发到公网。
- 前端资源按锁文件构建到 `workspace-ui/dist/`。浏览器从本机加载编辑器、KaTeX、公式字体和图标，编辑时不依赖 CDN。修改网页源码后重新构建并重启。依赖版本变化时先执行 `npm ci`。
- `workspace serve` 内置文件监听，窗口关闭后只要进程仍在就会继续扫描。按 Ctrl+C 退出。该进程独占工作区写入锁，不要同时启动 `workspace watch` 或 `workspace scan`。仍可正常用 VS Code 编辑 `knowledge/`。

## 在两个编辑器中验证

1. 在网页点「新建笔记」，标题填「输入整形」，目录填「系统动力学」。在编辑器输入文字、行内公式或独立公式。点击「保存到文件」后，用 VS Code 打开 `knowledge/系统动力学/输入整形.md`。新笔记在保存前不会创建文件或目录。
2. 在 VS Code 新建 `knowledge/四阶 S 形轨迹.md` 并写入 `参见 [[输入整形]]`。稳定保存几秒后，查看首页的两个节点和一条连线。可手动刷新目录。拖动背景平移，滚轮、双指或加减按钮缩放。单击节点阅读原文，查看局部图、反向链接和文中引用。返回后保留当前页面会话的图谱视角。
3. 在网页打开「编辑笔记」。可用 Vditor 即时渲染，点击公式修改 LaTeX，或切到「源码」对照预览。「双链」可检索并插入另一篇笔记。「查看改动」对照打开时的正文。按 Ctrl+S 或点击保存，回到 VS Code 检查同一路径的文件。
4. 在网页留一份未保存的改动，再从 VS Code 保存不同内容。网页保存时会拒绝过期版本。选择「下载草稿」或「手动合并」，对照磁盘原文和草稿。确认合并只把结果带回编辑器。再次保存前仍会校验版本。未保存的草稿只在当前页面内，刷新或关闭前请保存或下载。
5. 用 VS Code 把目标重命名为 `输入整形技术.md`。打开「链接检查」，核对旧引用和新目标。能唯一识别时网页继续跳到原 ID，其他文件的原文暂不自动改写。在引用方把链接改为 `[[输入整形技术]]` 并保存，待核对项随之消失。

首页的「研究方向」从现有笔记和阅读记录挑选关联主题，尚未接入 AI 导师。「最近阅读」以笔记永久 ID 记录在 `runtime/workspace-recent.json`，只保留最近 50 项。最近更新单独标出。首页按笔记对合并双向连线，命令行保留方向。大图优先显示关联数最多的 420 篇，仍可搜索其他笔记。图片和嵌入附件暂以文字占位，含特殊 HTML 或很长的正文使用源码模式。即时渲染可能规范化部分 Markdown，建议保存前查看改动。

## 只用命令行

不使用网页时可跳过 Node.js 和前端构建。首次初始化后，使用 `workspace watch` 持续监听，或手动运行一次 `workspace scan`。在另一个终端检索、查看图谱。

```sh
python -m thoughtflow --root "$HOME/ThoughtFlow-02-test" workspace search "输入整形"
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

在仓库根目录运行下列验证。浏览器测试会创建独立临时库并在结束后清理。首次使用 Playwright 时先安装 Chromium，或用环境变量 `CHROMIUM` 指定本机 Chromium 可执行文件。可用 `PYTHON` 指定已安装依赖的 Python 解释器。

```sh
python -m unittest discover -s tests -p "test_workspace*.py" -v
cd workspace-ui
npm test
npx playwright install chromium
npm run test:browser
```

旧库迁移、五万篇笔记的资源占用、批量引用修复、AI 导师与定时分析仍待后续验证或开发。
