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

0.2 只提供本机入口，构建和测试均独立于旧版。两个版本应使用独立的数据目录。旧版源码和迁移范围见[升级说明](docs/UPGRADE.md)。

## 用户服务的版本切换

[服务管理器](scripts/manage.py) 调用[发布工具](scripts/releases.py)从 Git 提交创建独立的运行目录，旧服务在构建期间继续运行。[用户服务及定时器](scripts/service.py)只在本机用户范围内管理。升级前先停写备份，在独立副本执行[候选版本预检](scripts/probe.py)，通过后替换程序链接并核对 HTTP 服务进程。回滚保留当前笔记，数据恢复需要显式选择备份并复制到另一个目录。详见[运行手册](docs/SERVICE.md)。

## 备份与版本保留

[本地清理](scripts/retention.py)与备份、升级、回滚共用运维锁，在成功结束维护后运行。清理失败不会启动程序回滚。定时备份按北京时间选择日、周、月代表副本，合并到同一个保留清单，不再复制目录。人工创建的备份和首次安装备份长期保留。具体规则和预览命令见[运维手册](docs/SERVICE.md#本地自动清理)。

## MCP 与人工审核

[协议入口](thoughtflow/workspace/mcp_api.py)与 HTTP 工作台共享活跃图谱和工作区写锁。[stdio 桥接](scripts/mcp_bridge.py)只转发字节消息。两种入口均使用按库绑定的独立客户端令牌，权限决定可发现和可调用的工具。接入层不会启动第二个目录监听器。管理和审核操作仅暴露于本机网页接口。

[审核队列](thoughtflow/workspace/review.py)独立于可重建的检索索引。客户端提供问题、理由和参考来源，服务记录客户端身份和原始建议。按请求编号处理重试。审核时按目标 ID、路径、当前版本、原文和候选结果生成预览摘要。批准时重算并复用已有文件写入流程。双链使用和阅读器相同的历史路径规则。正式笔记仍以 Markdown 保存。

[审核界面](workspace-ui/src/review.js)复用 Markdown、KaTeX 和行差异展示。共享记忆在单独授权下可读，与站内导师配置分开。复制工作区时保留建议、决定和记忆，排除授权记录。具体限制见[接入说明](docs/MCP.md)。

## 远程访问

[独立上游](thoughtflow/workspace/remote.py)与本机工作台共享工作区和写锁，使用独立路由表。没有管理端点或静态文件回退。管理员通过离线脚本设定唯一的 HTTPS 源及可信回调。外部请求头只参与校验，不能改变颁发者或令牌受众。

[OAuth 授权](thoughtflow/workspace/oauth.py)面向个人工作区。用户须能进入可信本机工作台获取限时配对码，再在外部浏览器确认。公开动态注册本身不授予资料访问权限。PKCE 绑定客户端和授权码，刷新轮换在持久化事务中完成。配对、授权页和授权码仅留在内存。独立令牌默认不向远程入口开放。旧配置没有远程绑定字段，继续按本机处理。

[私有隧道](docs/REMOTE_MCP.md)可通过 stdio 复用本机授权。隧道二进制及其控制面凭据由操作者管理，应用不自动下载、注册、切换或启动它。
