"""Operator-owned settings. The public identity never comes from request headers."""
from ipaddress import ip_address
import json
import re
from urllib.parse import urlsplit

from ..store import Error, atomic, check, dumps, uid

CONFIG = "remote-mcp.json"
DEFAULT_PORT = 17842


def validate_url(value, *, callback=False):
    check(isinstance(value, str) and 0 < len(value) <= 1024 and
          re.fullmatch(r"[A-Za-z0-9./:_~\[\]-]+", value), "请使用完整地址，不含查询、片段或通配符")
    try:
        parsed = urlsplit(value)
        host, port = parsed.hostname, parsed.port
        check(host and port != 0, "地址或端口无效")
        try:
            ip = ip_address(host)
            loopback = ip.is_loopback
            label = f"[{host}]" if ip.version == 6 else host
        except ValueError:
            check(len(host) <= 253 and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s)
                                         for s in host.split(".")), "域名无效")
            loopback = host == "localhost"
            label = host
        allowed_local = callback and loopback and parsed.scheme == "http" and port
        check(parsed.scheme == "https" or allowed_local, "必须使用 HTTPS，本机回调可指定 HTTP 和固定端口")
        check((parsed.scheme, port) not in (("https", 443), ("http", 80)), "请省略默认端口")
        authority = f"{label}:{port}" if port else label
        if not callback:
            check(not parsed.path, "公开地址只填 https://域名，不含路径或末尾斜线")
        else:
            check(parsed.path and not any(p in {".", ".."} for p in parsed.path.split("/")),
                  "请填写完整回调路径")
        check(value == f"{parsed.scheme}://{authority}{parsed.path}", "请使用小写域名及规范端口")
    except ValueError as exc:
        raise Error("地址无效") from exc
    return value


def validate(origin, port, redirects):
    validate_url(origin)
    check(type(port) is int and 1024 <= port <= 65535, "内部端口应为 1024 至 65535")
    check(isinstance(redirects, list) and 1 <= len(redirects) <= 24, "请指定 1 至 24 个可信回调地址")
    for uri in redirects:
        validate_url(uri, callback=True)
    check(len(set(redirects)) == len(redirects), "回调地址重复")


def load(store):
    path = store.runtime / CONFIG
    if not path.exists() and not path.is_symlink():
        return None
    check(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1, "远程接入配置路径无效")
    data = json.loads(path.read_bytes())
    check(isinstance(data, dict) and data.get("vault") == store.id and
          re.fullmatch("site_[0-9a-f]{32}", str(data.get("site"))), "远程接入配置不属于本库")
    validate(data.get("origin"), data.get("port"), data.get("redirects"))
    return data


def configure(store, origin, port, redirects):
    validate(origin, port, redirects)
    old = load(store)
    settings = dict(vault=store.id, origin=origin, port=port, redirects=sorted(redirects))
    if old and all(old[k] == v for k, v in settings.items()):
        return old
    settings["site"] = uid("site")
    atomic(store.runtime / CONFIG, dumps(settings).encode())
    return settings
