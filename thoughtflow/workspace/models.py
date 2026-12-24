"""OpenAI-compatible chat transport. Only a configured, confirmed source is used."""
import json
import os
from urllib import error, parse, request

from ..knowledge import field
from ..store import Error, check, dumps

LOCAL = {"localhost", "127.0.0.1", "::1"}


def validate_url(value, remote):
    base = field(value, 512).rstrip("/")
    try:
        parts = parse.urlsplit(base)
        port = parts.port
    except ValueError as exc:
        raise Error("模型地址无效") from exc
    check(base.isascii() and not any(c.isspace() or ord(c) < 32 or c in "\\?#" for c in base)
          and parts.scheme in ("http", "https") and parts.hostname and parts.username is None
          and port != 0 and not parts.path.endswith("/chat/completions"),
          "请填写 API 根地址，不要包含密钥、查询参数或 /chat/completions")
    if parts.hostname not in LOCAL:
        check(parts.scheme == "https" and remote is True,
              "使用外部接口需指定 HTTPS 地址并明确允许发送资料", 403)
    return base


def configured_key(base):
    # Never forward an environment key to a different URL chosen in the UI.
    if os.getenv("THOUGHTFLOW_BASE_URL", "").strip().rstrip("/") == base:
        return os.getenv("THOUGHTFLOW_API_KEY", "").strip()
    return ""


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def complete(profile, key, system, data):
    base = validate_url(profile["base"], profile["remote"])
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    payload = dict(model=profile["model"], messages=[
        {"role": "system", "content": system},
        {"role": "user", "content": dumps(data)},
    ], temperature=0.2, stream=False)
    try:
        req = request.Request(base + "/chat/completions", data=dumps(payload).encode(), headers=headers)
        client = request.build_opener(request.ProxyHandler({}), NoRedirect())
        with client.open(req, timeout=40) as response:
            raw = response.read(1_000_001)
        check(len(raw) <= 1_000_000, "模型回复过长", 502)
        text = json.loads(raw)["choices"][0]["message"]["content"]
        check(isinstance(text, str) and text.strip() and len(text) <= 48000, "模型回复为空或过长", 502)
        check(not key or key not in text, "回复包含敏感凭据，已丢弃", 502)
        return text.strip()
    except error.HTTPError as exc:
        raise Error(f"模型接口返回 HTTP {exc.code}，请检查地址、密钥或模型名称", 502) from None
    except (OSError, TypeError, KeyError, IndexError, ValueError, RecursionError):
        raise Error("无法连接模型或回复格式异常，请检查接口", 502) from None


def object_reply(text):
    """Accept plain JSON and the single fenced block common in chat APIs."""
    try:
        clean = text.strip()
        if clean.startswith("```") and clean.endswith("```"):
            clean = clean[3:-3].strip()
            if clean[:4].lower() == "json":
                clean = clean[4:].lstrip()
        data = json.loads(clean)
        check(isinstance(data, dict), "模型需要返回 JSON 对象", 502)
        # Escaped unpaired surrogates must not poison the UTF-8 history/cache.
        dumps(data).encode()
        return data
    except (AttributeError, ValueError, TypeError, RecursionError, OverflowError):
        raise Error("模型回复格式无效，未采用", 502) from None
