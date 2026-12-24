# 远程 MCP · 独立 HTTPS 入口

[反向代理示例](../examples/nginx/thoughtflow-mcp.conf)适用于 Nginx 与 ThoughtFlow 位于同一台可信主机、Nginx 直接终止 TLS 的场景。示例使用专用域名 `mcp.example.com`，只转发远程网关需要的请求。**请保留本机工作台的访问限制。** 代理上游为 `127.0.0.1:17842`，本机管理端口和远程网关端口均不需要开放公网入站。

## 配置核对

1. 为独立域名准备 DNS 和有效的 HTTPS 证书。按 [MCP 指南](MCP.md) 配置远程网关，将公开根地址设为 `https://mcp.example.com`。客户端访问地址为 `https://mcp.example.com/mcp`。授权回调地址另按各客户端的实际需求填写。
2. 复制示例，在 Nginx 的 `http {}` 中包含一次。它包含独立的 `server {}`、请求匹配和限流定义。替换 `server_name`、`$http_host` 的比较值、证书及私钥路径。若自定义了远程网关端口，请同步更新 `proxy_pass`。不要覆盖已有站点的配置。
3. 若外部使用 8443，改用 `listen 8443 ssl`，将 `$http_host` 比较值改为 `mcp.example.com:8443`，公开根地址也带上 `:8443`。域名、证书和 `server_name` 不带端口。标准 443 的示例使用省略端口的形式。
4. 上线前在目标环境用 `nginx -t` 验证包含证书路径的实际配置。检查是否有其他代理层记录请求参数、认证头或表单正文。示例关闭了该站点的访问日志和错误日志，故障定位时优先看下方诊断和不含请求内容的状态统计。不要将认证信息写进日志。

| 请求 | 用途 |
| --- | --- |
| `GET /.well-known/oauth-protected-resource/mcp` 和 `GET /.well-known/oauth-protected-resource` | 获取受保护资源信息 |
| `GET /.well-known/oauth-authorization-server` | 获取授权服务器信息 |
| `GET /oauth/authorize`、`POST /oauth/authorize` | 浏览器打开授权页和提交表单。只有 GET 接受查询参数 |
| `POST /oauth/register`、`POST /oauth/token`、`POST /oauth/revoke` | 注册客户端、兑换或刷新令牌、撤销授权 |
| `POST /mcp`、`GET /mcp` | MCP 调用及传输能力检测。当前 GET 可能返回 405 |

其他请求均被拒绝，包含工作台首页、`/v2/` 管理接口和 `/healthz`。模板不会把任意转发头或 Cookie 交给应用。它将上游协议固定为 HTTPS，保留核对过的 Host、浏览器 Origin 和必要协议头。模板按连接来源地址限流，OAuth 端点另有更低的速率限制。若多个客户端共用出口，收到 429 时先降低重试频率。

## 诊断

从仓库根目录运行[检查脚本](../scripts/check_remote.py)。以下地址为占位示例，运行前换成自己已启用的站点。

```sh
python scripts/check_remote.py --origin https://mcp.example.com
python scripts/check_remote.py --origin https://mcp.example.com --check-token
```

第一条命令检查 TLS、未授权 POST 的 401 质询、资源元数据、授权服务器地址和 PKCE S256 声明。默认忽略环境中的令牌。第二条会额外使用已有的访问令牌初始化 MCP 并统计可用工具。按终端提示输入，或通过安全配置提供环境变量 `THOUGHTFLOW_MCP_TOKEN`。不要使用刷新令牌或一次性配对码。脚本不注册客户端、不申请授权、不调用具体工具、不跟随重定向。

使用私有测试 CA 时可加 `--ca-file /path/to/ca.pem`，主机名和证书链仍需匹配。若检查失败，先核对域名、证书、外部端口与配置的公开根地址。421 通常提示 Host 不匹配。502 时请确认工作台已启动、远程功能已启用且上游端口对应远程网关。带令牌检查返回 401 时请核对有效期、访问范围和撤销状态。
