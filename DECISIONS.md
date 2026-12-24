# ThoughtFlow 0.2 架构决定

## 当前正文只有一份

[文件适配器](thoughtflow/workspace/files.py) 读写工作目录。[扫描器](thoughtflow/workspace/sync.py) 对稳定变化补 ID，以内容摘要与路径决定是否追加版本。网页提交必须带基础版本。旧版的追加式提交格式和 SQLite FTS5 由 [Store](thoughtflow/store.py) 复用。

## 关系来自 Markdown

[链接解析](thoughtflow/workspace/links.py) 收集 Wiki 双链与相对 Markdown 引用，统一为笔记 ID。阅读页直接使用后端解析出的目标，保留历史路径与歧义判断。图谱和检索投影可以重建，人工修改只发生在工作文件中。

## 一个本机写入者

[网页服务](thoughtflow/workspace/web.py) 同时负责目录监听和本地 HTTP API。命令行写操作与网页共用工作区锁。服务只读取前端构建目录里的静态文件。工作库与前端资源分开，浏览器不需要文件夹访问授权。

[网页源码](workspace-ui/src/) 使用 Vditor、KaTeX 和可缩放的交互图。编辑器启动时再加载 Vditor。长文和特殊内容可直接用源码模式处理。当前分支不加载旧版浏览器 Python 内核。

## AI 只读

[模型适配器](thoughtflow/workspace/models.py) 和[导师任务](thoughtflow/workspace/mentor.py) 独立于 Markdown 主流程。模型调用在写入锁外执行，问题与回答前后核对笔记版本。定时分析先记录下一次触发时间再派发。返回主题只关联输入中存在的来源。对话、建议与正式笔记的保存边界见[导师文档](docs/MENTOR.md)。

## 版本隔离

0.1.4 的 UI、服务器、部署工具、示例和原始评审基线统一[归档](legacy/README.md)。0.2 只提供本机入口。旧客户端不应把 0.2 工作目录当作旧版数据根。
