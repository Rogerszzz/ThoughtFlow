# 0.2 本机启动与排错

此版只绑定 `127.0.0.1`，没有网页登录。请在可信的单人电脑运行。本文介绍前台模式。Linux 常驻运行、定时备份和版本切换见[用户服务](SERVICE.md)。启动器不修改 Nginx，请勿直接转发到公网。

## 使用启动器

在仓库根目录执行。Windows 可以直接运行 [Start.cmd](../Start.cmd) 或 [Example.cmd](../Example.cmd)。Linux 和 macOS 可使用 [start.sh](../start.sh) 或 [example.sh](../example.sh)。前台入口都调用 [start.py](../scripts/start.py)。若已安装 0.2 用户服务，无参数 `./start.sh` 管理后台服务，`./start.sh --local` 明确选择前台模式。

```sh
python scripts/start.py --prepare-only
python scripts/start.py --example --no-browser
```

第二行打开本机示例服务。访问 [示例首页](http://127.0.0.1:17840/)。Ctrl+C 停止。省略 `--example` 使用个人库和 [个人首页](http://127.0.0.1:17839/)。

要单独选择位置，可以在 Windows PowerShell 运行 `.\Start.cmd --root "D:\资料\个人笔记"`，在 Linux 或 macOS 运行 `./start.sh --local --root "$HOME/资料/个人笔记"`。示例入口同样支持 `--root`。请将资料目录和源码检出目录分开，尤其注意 Windows 不区分文件名大小写。早期前台库的路径见[升级说明](UPGRADE.md)。

| 参数 | 行为 |
| --- | --- |
| `--root "路径"` | 指定个人库或示例库根目录，默认分别为 `~/thoughtflow`、`~/examples/thoughtflow`。目录包含 `knowledge/`，不要选中 `knowledge/` 本身 |
| `--example` | 在新目录创建演示资料，或打开带相同库号的演示库。不会向已有个人库混入示例 |
| `--prepare-only` | 只安装环境和构建网页，不启动服务，不创建知识库 |
| `--rebuild` | 重新检查并安装 Python 与前端依赖，重新构建静态资源 |
| `--no-browser` | 仅在终端打印本机 URL |
| `--port 17843` | 改用指定端口。传入 0 可自动分配空闲端口 |

首次准备需要 Python 3.12、venv、pip、SQLite FTS5、Node.js 20+ 和 npm。脚本跟踪依赖和网页源码的内容变化。仓库移动、解释器升级或前端资源不全时可以重新准备。Linux 可通过 `PYTHON` 指定 Python 解释器。Windows 启动器首选 `py -3`，也可以手动调用指定解释器。

## 手动构建

以下命令假定已经进入所选 Python 虚拟环境，示例使用一个全新的测试库。只需要命令行时可跳过 npm 两行和最后一行。

```sh
python -m pip install -r requirements-workspace.txt
npm --prefix workspace-ui ci
npm --prefix workspace-ui run build
python -m thoughtflow --version
python -m thoughtflow --root "$HOME/testing/thoughtflow" workspace init
python -m thoughtflow --root "$HOME/testing/thoughtflow" workspace serve
```

`init` 只用于首次创建。后续直接运行 `workspace serve`。要用示例数据，在空目录将 `init` 换成 `demo`。手动运行服务默认端口是 17839，启动器会给示例库另选 17840。使用 `--root` 时始终写在 `workspace` 之前。详见[命令索引](WORKSPACE.md)。

## 排错

- 工作区类型不匹配时检查是否误用了示例入口，保留库标记，旧库先按[迁移说明](UPGRADE.md)离线备份并转换。
- 端口被占用时换端口。出现写入锁错误时，检查同一工作区是否另开了 `serve` 或离线维护脚本。关闭网页不会终止进程。
- 页面提示无法同步时，先在外部编辑器修复报错文件的 YAML 或重复 ID，再点「同步目录」。单篇异常不会阻止其他健康笔记的操作。先下载尚未保存的网页草稿。
- 页面资源不全时，在项目根目录执行 `python scripts/start.py --prepare-only --rebuild`。模型连接、密钥和时区见 [导师配置](MENTOR.md)。

## 接入外部 AI

服务启动后打开「系统设置 → MCP 接入 → 新建令牌」。个人库与示例库的地址和授权分别管理。共享现有工作台进程，不需要额外启动数据库、模型或 MCP 守护进程。详见 [HTTP、stdio 与权限](MCP.md)。

跨设备使用请按[远程接入](REMOTE_MCP.md)选用 OpenAI 私有隧道或 HTTPS 入口。配置脚本须对正确的工作区执行。HTTPS 入口只额外监听本机上游，默认端口为 17842。工作台与上游不能选同一端口。
