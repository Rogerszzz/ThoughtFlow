# 远程 MCP 与 OAuth

先按使用场景选一种入口。同一个工作区可以同时服务本机、私有隧道和 HTTPS 客户端。所有入口共用[十个 MCP 工具与审批规则](MCP.md)，都不能直接批准建议。

| 使用场景 | 建议入口 | 需要做的准备 |
| --- | --- | --- |
| 私人 ChatGPT 插件，只给自己的 OpenAI 环境使用 | [Secure MCP Tunnel + stdio](#私有隧道) | 在受信主机运行隧道客户端，给它一个专用的本机令牌。可以保持远程网关关闭 |
| ChatGPT 或 OpenCode 通过标准 URL 接入 | [HTTPS + OAuth](#配置-https-入口) | 独立 HTTPS 地址、允许的回调地址、工作台一次性配对码 |
| 支持自定义请求头的远程程序 | [HTTPS + 独立令牌](#独立令牌) | 同一个 HTTPS 入口，在签发令牌时额外允许远程使用 |
| 同机程序 | [本机 HTTP 或 stdio](MCP.md) | 不用启用远程网关 |

工作台是可信单人应用。请只在自己控制的主机上运行。**工作台端口 17839 含无登录的管理功能，不要将其作为公网代理上游。** 需要在另一台电脑管理时，可用已有的受保护管理通道访问，保留工作台的本机 Host 和 Origin 校验。

## 配置 HTTPS 入口

远程入口默认关闭。应用不会安装 Nginx、申请证书、调整防火墙或覆盖旧隧道。请先准备独立 HTTPS 站点。示例中的域名、工作区目录、回调地址都需要按自己的环境核对。

1. 在客户端查看它要求的完整回调地址，逐个列入允许清单。仅添加你实际使用并信任的回调。没有部署 OpenCode 时可以删去第二条。对于 ChatGPT，以管理页显示的地址为准，固定地址和带连接编号的地址不能互换。
2. 先停止要配置的 0.2 工作台。前台用 Ctrl+C，用户服务用 `./stop.sh`。在仓库根目录使用已经安装依赖的解释器执行。`--root` 指向包含 `knowledge/` 的工作区，前台默认目录为 `$HOME/thoughtflow`，用户服务默认目录为 `$HOME/data/thoughtflow`。

```sh
book="$HOME/thoughtflow"
py=".venv-02/bin/python"
"$py" scripts/remote_mcp.py configure --root "$book" \
  --origin https://mcp.example.com --port 17842 \
  --redirect-uri https://chatgpt.com/connector_platform_oauth_redirect \
  --redirect-uri http://127.0.0.1:35432/callback
"$py" scripts/remote_mcp.py status --root "$book"
```

用户服务请先根据 `./status.sh` 的输出改写 `book` 和 `py`。例如默认安装使用 `book="$HOME/data/thoughtflow"` 和 `py="$HOME/.local/share/thoughtflow/current/.venv-02/bin/python"`。源码检出与当前应用需都含远程接入功能。Windows 前台模式使用 `.\.venv-02\Scripts\python.exe`。

3. 按原方式重新启动工作台。进程在原端口之外增加一个独立的 `127.0.0.1:17842` 上游。请为它选择与工作台、代理和其他服务不同的固定端口。启动时端口冲突会报错退出。
4. 按[专用 Nginx 示例和自检](REMOTE_PROXY.md)配置 HTTPS。代理只转发 MCP、发现和授权端点。公开地址要求 HTTPS 源，不带路径、尾斜线、用户名、查询或片段。代理需传入完全匹配的 Host 和唯一的 `X-Forwarded-Proto: https`，不得转发其他站点的请求。若请求带 Origin，须与公开源一致。授权表单确认必须带该 Origin。
5. 用 `python scripts/check_remote.py --origin https://mcp.example.com` 核对 TLS、未授权质询和发现地址。网页「系统设置 → MCP 接入」显示已配置的地址和授权状态。显示「仅本机」时，可点击「查看启用步骤」。启用网关和修改允许的回调地址仍使用上述离线脚本。

### 授权操作

1. 在客户端添加 `https://mcp.example.com/mcp`，选择 OAuth 和动态客户端注册（DCR）。授权页由客户端发起。直接访问不带参数的授权端点会失败。
2. 核对授权页域名、回调和权限。名称由客户端提供，不能单凭名称判断身份。不要批准其他人发来的登录链接。
3. 在可信工作台打开「系统设置 → MCP 接入 → 配置配对」，选择相同的回调。默认勾选笔记和提交，记忆需单独勾选。生成配对码，回到原授权页输入并确认。配对码有效期五分钟，每个回调只保留最新一枚。请勿发给 AI 或放入命令行。
4. 授权成功后浏览器返回客户端。笔记与提交合计八项工具，勾选记忆并让客户端同时申请才有十项。权限取注册范围、客户端请求和配对范围的交集。只给读取笔记权限时有五项。拒绝会返回 `access_denied`，不给授权码。
5. 在「MCP 接入」点「刷新列表」，查看或撤销对应客户端的授权。撤销令牌不会删除已提交的草稿、笔记或已批准的记忆。

### ChatGPT

在插件或 MCP 服务器管理页新建连接。选择 URL 和 OAuth，填写 `https://mcp.example.com/mcp`。使用 DCR 时无需手填客户端密钥。此实现发布 `registration_endpoint`，通过授权响应的 `iss` 标明颁发者。回调以连接页面给出的完整值为准，例如 `https://chatgpt.com/connector_platform_oauth_redirect` 或 `https://chatgpt.com/connector/oauth/<callback_id>`。不要把带尖括号的示例照抄进配置。连接后刷新工具列表，先测试搜索。再指定一个主题，请 AI 展示完整预览，核对未产生草稿。明确确认提交后，再去工作台核对该条草稿。详见[对话确认规则](MCP.md#给外部-ai-的操作约定)。

本版不支持 CIMD、预先登记的客户端、OIDC 登录或多用户账户。旧版令牌、OAuth 授权与原插件工具列表不会自动迁移。具体产品行为见 [OpenAI 插件认证文档](https://developers.openai.com/plugins/build/auth)。

### OpenCode

[OAuth 示例](../examples/opencode-oauth.json)使用 OpenCode V2 的 `mcp.servers` 配置。合并到自己的配置中，替换域名。固定端口便于在允许清单中精确匹配。端口被占用时，请在两端同步换成另一个端口。旧客户端的配置层级和回调路径可能不同，请按[所用版本的说明](https://opencode.ai/docs/mcp-servers/)调整。

```sh
opencode mcp auth thoughtflow
opencode mcp list
```

需要记忆时，在客户端授权请求中加入 `memory`，重新授权，并在本机配对时勾选记忆。

### 独立令牌

在本机「系统设置 → MCP 接入 → 新建令牌」单独新建客户端，显式勾选「同时允许从远程 MCP 地址使用此令牌」。旧令牌及新建时未勾选的令牌均只能本机使用。使用 `Authorization: Bearer <令牌>` 连接 HTTPS 地址，参照 [OpenCode 令牌示例](../examples/opencode-bearer.json)。它从进程环境读取 `THOUGHTFLOW_MCP_TOKEN`。适合支持自定义头的程序。ChatGPT 可选上面的 OAuth 或下方的私有隧道。

独立令牌持续有效，建议每个客户端单独发放，定期更换。在「MCP 接入」的客户端列表中按名称撤销。`--check-token` 可在终端通过隐藏输入验证令牌，不调用业务工具。

## 私有隧道

OpenAI Secure MCP Tunnel 通过 `tunnel-client` 主动向 OpenAI 建立出站 HTTPS 连接。该进程取回待执行的 MCP 请求，转发给本机 stdio 进程或 HTTP 服务，并把结果送回。它与 SSH 端口转发是两种不同的传输方式。OpenAI 控制面的凭据由隧道客户端管理，ThoughtFlow 工作台令牌只用于访问本机 MCP。一个共享的 stdio 入口会让所有能使用该隧道的调用方共享同一组权限。请只在可信的个人范围内使用。

**试用新版本时保留已有隧道配置。** 建议用新的测试隧道和独立 profile 演练。无需对外开放工作台或启用 HTTPS 网关。

1. 启动 0.2 个人库。在「系统设置 → MCP 接入 → 新建令牌」创建专用客户端，保持远程选项关闭。只授予必要的权限。
2. 用运行隧道的 Linux 用户创建专用令牌文件。下面的 Bash 示例不把令牌放入命令历史，也不覆盖已有文件。输入的是 ThoughtFlow 令牌。不要填 OpenAI API Key。

```bash
config="$HOME/.config/thoughtflow"
(
  set -eu
  umask 077
  mkdir -p "$config"
  set -C
  read -rsp 'ThoughtFlow 令牌 ' tf_token
  printf '\n'
  printf '%s\n' "$tf_token" > "$config/tunnel.token"
)
./examples/tunnel-stdio.sh --config-dir "$config" --check
```

3. [stdio 启动脚本](../examples/tunnel-stdio.sh)会定位受管服务的配置目录，读取其中的 `tunnel.token`，并从 `instance.json` 获取端口。自定义或旧版安装请先将上面的 `config` 换成 `./status.sh` 所列的实际路径。未安装服务时默认使用 17839。可单独覆盖端口和令牌路径，例如 `./examples/tunnel-stdio.sh --port 17843 --token-file "$HOME/private/ai.token" --check`。实际桥接时去掉 `--check`。脚本只启动桥接，不开第二个工作区。令牌文件要求绝对路径、归当前用户所有、无组或其他用户权限、无符号链接或硬链接。
4. 使用 OpenAI 提供的 `tunnel-client`。先执行 `tunnel-client help quickstart` 核对所装版本的参数。以下为支持 profile 的版本示意。请先按官方指引提供控制面凭据，并设置新测试隧道的 `TUNNEL_ID`。不要覆盖正在使用的配置文件。

```sh
tunnel-client init --sample sample_mcp_stdio_local --profile thoughtflow-test \
  --tunnel-id "$TUNNEL_ID" --mcp-command "$PWD/examples/tunnel-stdio.sh"
tunnel-client doctor --profile thoughtflow-test --explain
tunnel-client run --profile thoughtflow-test
```

5. 在 ChatGPT 的新 MCP 连接中选择 Tunnel 并选中测试隧道。采用上面的 stdio 固定凭据方式时，客户端不另行发起 ThoughtFlow OAuth 授权。只有隧道客户端持续运行，转发才能工作。若另选 OAuth，授权服务和回调仍需可达，隧道不会自动公开授权页。

官方参考见 [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)。此仓库不打包 OpenAI 的二进制程序，也不替你注册或切换隧道。

## 关闭与更换

停止对应工作台后运行 `"$py" scripts/remote_mcp.py disable --root "$book"`，再按原方式启动。命令不改 Nginx。若不再使用，请独立下线对应代理。关闭远程入口不会停掉独立的 stdio 隧道，需另行撤销隧道专用令牌或停止它的客户端。

重复提交相同配置会保留授权。改变公开源、上游端口或回调集合，以及关闭再启用，都会让原来的远程授权失效。独立令牌仍可用于原工作区本机，若要彻底禁用请在「系统设置 → MCP 接入」撤销。恢复副本默认关闭远程入口，须重新配置并授权。

## 协议与排错

| 项目 | 约定 |
| --- | --- |
| 发现 | `/.well-known/oauth-protected-resource/mcp` 及根路径变体，`/.well-known/oauth-authorization-server` |
| 客户端 | `POST /oauth/register`。每次注册一个完整可信回调。仅 HTTPS，回环回调可使用有固定端口的 HTTP。禁止通配、查询和片段 |
| 授权 | `GET /oauth/authorize` 需要 `response_type=code`、`state`、`client_id`、`redirect_uri`、`resource`、`code_challenge` 和 `code_challenge_method=S256`。授权页有效期十分钟 |
| 令牌 | `POST /oauth/token` 使用表单，支持 `none`、`client_secret_basic`、`client_secret_post`。授权码单次使用，有效期 90 秒。兑换时带原回调、`code_verifier` 和 `resource` |
| 刷新与撤销 | 访问令牌最长一小时。含刷新权限的授权最长 30 天，每次刷新轮换两个令牌。刷新必须带原 `resource`。重放已用刷新令牌会撤销同一授权。`POST /oauth/revoke` 可撤销当前访问或刷新令牌 |
| 资源绑定 | 公开源加 `/mcp`，例如 `https://mcp.example.com/mcp`。授权、兑换和刷新必须一致。OAuth 令牌不能用于本机工作台入口 |
| 401、403 | 先检查客户端使用了正确的库、地址和授权方式。权限不足时重新授权。Host、Origin 或代理协议不匹配也会拒绝 |
| 400、429 | 核对回调、`resource`、PKCE 和配对码。配对码用过或输错时请重新发起连接。达到限流或配额时稍后再试或撤销不用的连接 |

参考 [MCP Authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization) 和 [OAuth 安全实践](https://www.rfc-editor.org/rfc/rfc9700)。本版定位为个人单机工作区，自动测试范围与限制见[验证说明](VERIFICATION.md)。
