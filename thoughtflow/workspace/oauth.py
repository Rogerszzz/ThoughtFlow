"""Single-user authorization-code provider for the dedicated HTTPS MCP resource.

All operations share WorkspaceApp.lock. The workbench authenticates the owner by
issuing a short-lived, callback-bound capability. Browser transactions are never
persisted. Durable credentials are high-entropy opaque values stored as digests.
"""
from base64 import b64decode, urlsafe_b64encode
from contextlib import closing, contextmanager
import hashlib
import re
import secrets
import sqlite3
import time
from urllib.parse import urlencode

from ..store import check, digest, now, uid
from . import remote_config
from .mcp_api import SCOPES

PAIR_SECONDS = 300
ACCESS_SECONDS = 3600
GRANT_SECONDS = 30 * 86400
METHODS = ("none", "client_secret_basic", "client_secret_post")
GRANTS = ("authorization_code", "refresh_token")
SCHEMA = """
CREATE TABLE IF NOT EXISTS binding(vault TEXT NOT NULL, site TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS clients(
 id TEXT PRIMARY KEY, name TEXT, callback TEXT, method TEXT, secret TEXT, created INTEGER, refresh INTEGER, scopes TEXT);
CREATE TABLE IF NOT EXISTS grants(
 id TEXT PRIMARY KEY, client TEXT REFERENCES clients(id), scopes TEXT, created TEXT,
 audience TEXT, expires INTEGER, access TEXT UNIQUE, until INTEGER, refresh TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS spent(
 hash TEXT PRIMARY KEY, family TEXT REFERENCES grants(id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS spent_family ON spent(family);
"""


class OAuthError(Exception):
    def __init__(self, reason, status=400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def require(ok, reason="invalid_request", status=400):
    if not ok:
        raise OAuthError(reason, status)


def hashed(value):
    return digest(value.encode("utf-8"))


def ticket(prefix):
    return prefix + secrets.token_urlsafe(32)


def scope_list(raw):
    scopes = set(raw.split())
    require(scopes <= SCOPES and scopes & {"notes", "memory"}, "invalid_scope")
    return sorted(scopes)


def challenge_for(verifier):
    require(re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier), "invalid_grant")
    raw = hashlib.sha256(verifier.encode("ascii")).digest()
    return urlsafe_b64encode(raw).decode("ascii").rstrip("=")


class Authorization:
    def __init__(self, store):
        self.config = remote_config.load(store)
        self.site = None
        if not self.config:
            return
        self.site = self.config["site"]
        self.origin = self.config["origin"]
        self.resource = self.origin + "/mcp"
        self.path = store.runtime / "remote-oauth.sqlite"
        self.pairs, self.requests, self.codes = {}, {}, {}
        with self.db() as db:
            db.executescript(SCHEMA)
            row = db.execute("SELECT * FROM binding").fetchone()
            check(not row or row["vault"] == store.id, "OAuth 数据与工作区不匹配")
            if not row or row["site"] != self.site:
                db.execute("DELETE FROM grants")
                db.execute("DELETE FROM clients")
                db.execute("DELETE FROM binding")
                db.execute("INSERT INTO binding VALUES (?,?)", (store.id, self.site))
            self.cleanup(db)

    @contextmanager
    def db(self):
        check(not self.path.is_symlink() and (not self.path.exists() or
              (self.path.is_file() and self.path.stat().st_nlink == 1)), "OAuth 数据路径无效")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    @staticmethod
    def cleanup(db):
        db.execute("DELETE FROM grants WHERE expires<=?", (time.time(),))
        db.execute("DELETE FROM clients WHERE created<? AND id NOT IN (SELECT client FROM grants)",
                   (time.time() - 30 * 86400,))

    def metadata(self, protected):
        if protected:
            return dict(resource=self.resource, authorization_servers=[self.origin],
                        bearer_methods_supported=["header"], scopes_supported=sorted(SCOPES))
        return dict(issuer=self.origin, authorization_endpoint=self.origin + "/oauth/authorize",
                    token_endpoint=self.origin + "/oauth/token", registration_endpoint=self.origin + "/oauth/register",
                    revocation_endpoint=self.origin + "/oauth/revoke",
                    response_types_supported=["code"], grant_types_supported=list(GRANTS),
                    token_endpoint_auth_methods_supported=list(METHODS),
                    revocation_endpoint_auth_methods_supported=list(METHODS),
                    scopes_supported=sorted(SCOPES), code_challenge_methods_supported=["S256"],
                    authorization_response_iss_parameter_supported=True)

    def remember(self, table, key, value, duration, limit):
        for old in [k for k, v in table.items() if v["expires"] <= time.monotonic()]:
            table.pop(old)
        require(len(table) < limit, "temporarily_unavailable", 429)
        table[hashed(key)] = dict(value, expires=time.monotonic() + duration)

    @staticmethod
    def take(table, key, reason):
        entry = table.pop(hashed(key), None)
        require(entry and entry["expires"] > time.monotonic(), reason)
        return entry

    def manage(self, action, payload):
        """Local workbench only. No public route dispatches to this function."""
        if action == "status":
            if not self.site:
                return dict(enabled=False)
            with self.db() as db:
                rows = db.execute("SELECT g.id, c.name, c.callback AS redirect_uri, g.scopes, g.created "
                                  "FROM grants g JOIN clients c ON c.id=g.client WHERE g.expires>? "
                                  "ORDER BY g.created DESC", (time.time(),))
                clients = [dict(dict(row), scopes=row["scopes"].split()) for row in rows]
            return dict(enabled=True, origin=self.origin, port=self.config["port"],
                        redirects=self.config["redirects"], clients=clients)
        check(self.site, "远程入口尚未启用", 409)
        if action == "pair":
            uri, scopes = payload.get("redirect_uri"), payload.get("scopes")
            check(uri in self.config["redirects"], "请选择已配置的回调地址")
            check(isinstance(scopes, list) and set(scopes) <= SCOPES and set(scopes) & {"notes", "memory"},
                  "必须选择笔记或记忆权限")
            code = secrets.token_urlsafe(20)
            # Only the most recently issued pairing code for each callback is usable.
            self.pairs = {k: v for k, v in self.pairs.items() if v["uri"] != uri}
            self.remember(self.pairs, code, dict(uri=uri, scopes=sorted(set(scopes))), PAIR_SECONDS, 24)
            return dict(code=code, expires_in=PAIR_SECONDS)
        check(action == "revoke", "没有此操作", 404)
        with self.db() as db:
            row = db.execute("DELETE FROM grants WHERE id=?", (payload.get("id"),))
            check(row.rowcount, "该授权已失效", 404)
        return {}

    def register(self, p):
        uris = p.get("redirect_uris")
        require(isinstance(uris, list) and len(uris) == 1 and uris[0] in self.config["redirects"],
                "invalid_redirect_uri")
        method = p.get("token_endpoint_auth_method", "client_secret_basic")
        require(method in METHODS, "invalid_client_metadata")
        grants = p.get("grant_types", list(GRANTS))
        require(isinstance(grants, list) and "authorization_code" in grants and
                all(x in GRANTS for x in grants) and p.get("response_types", ["code"]) == ["code"],
                "invalid_client_metadata")
        name = p.get("client_name") or "MCP 客户端"
        require(isinstance(name, str) and name.strip() and len(name) <= 64 and name.isprintable(),
                "invalid_client_metadata")
        scopes = scope_list(p["scope"]) if p.get("scope") else sorted(SCOPES)
        created = int(time.time())
        result = dict(client_id=uid("oc"), client_id_issued_at=created, client_name=name,
                      redirect_uris=uris, token_endpoint_auth_method=method, grant_types=grants,
                      response_types=["code"], scope=" ".join(scopes))
        secret = None
        if method != "none":
            result.update(client_secret=ticket("tfcs_"), client_secret_expires_at=0)
            secret = hashed(result["client_secret"])
        with self.db() as db:
            self.cleanup(db)
            # Bound public registration state without ever evicting an active grant.
            if db.execute("SELECT count(*) FROM clients").fetchone()[0] >= 512:
                db.execute("DELETE FROM clients WHERE id IN (SELECT id FROM clients WHERE created<? "
                           "AND id NOT IN (SELECT client FROM grants) ORDER BY created LIMIT 32)",
                           (time.time() - 600,))
            require(db.execute("SELECT count(*) FROM clients").fetchone()[0] < 512,
                    "temporarily_unavailable", 429)
            db.execute("INSERT INTO clients VALUES(?,?,?,?,?,?,?,?)",
                       (result["client_id"], name, uris[0], method, secret, created, "refresh_token" in grants,
                        result["scope"]))
        return result

    def begin(self, p):
        require(p.get("response_type") == "code", "unsupported_response_type")
        require(p.get("resource") == self.resource, "invalid_target")
        require(p.get("code_challenge_method") == "S256" and
                re.fullmatch("[a-zA-Z0-9_-]{43}", p.get("code_challenge", "")))
        require(1 <= len(p.get("state", "")) <= 1024)
        with self.db() as db:
            client = db.execute("SELECT * FROM clients WHERE id=?", (p.get("client_id"),)).fetchone()
        require(client and client["callback"] == p.get("redirect_uri"))
        scopes = scope_list(p.get("scope") or client["scopes"])
        require(set(scopes) <= set(client["scopes"].split()), "invalid_scope")
        request = ticket("req_")
        entry = dict(client=client["id"], name=client["name"], uri=client["callback"], state=p["state"],
                     scopes=scopes, challenge=p["code_challenge"])
        self.remember(self.requests, request, entry, 600, 256)
        return request, entry

    def consent(self, p):
        req = self.take(self.requests, p.get("request", ""), "invalid_request")
        response = dict(state=req["state"], iss=self.origin)
        if p.get("decision") == "deny":
            response["error"] = "access_denied"
        else:
            require(p.get("decision") == "allow")
            pair = self.take(self.pairs, p.get("code", "").strip(), "access_denied")
            require(req["uri"] == pair["uri"], "access_denied")
            scopes = set(pair["scopes"]).intersection(req["scopes"])
            require(scopes & {"memory", "notes"}, "invalid_scope")
            response["code"] = ticket("ac_")
            self.remember(self.codes, response["code"], dict(req, scopes=sorted(scopes)), 90, 128)
        return req["uri"] + "?" + urlencode(response)

    def identify(self, p, auth):
        client_id = p.get("client_id")
        secret = p.get("client_secret")
        method = "client_secret_post" if secret is not None else "none"
        if auth is not None:
            require(auth[:6].lower() == "basic " and secret is None, "invalid_client", 401)
            try:
                user, sep, secret = b64decode(auth[6:], validate=True).decode("ascii").partition(":")
            except ValueError as exc:
                raise OAuthError("invalid_client", 401) from exc
            require(sep and (client_id is None or client_id == user), "invalid_client", 401)
            client_id, method = user, "client_secret_basic"
        with self.db() as db:
            client = db.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone()
        require(client and client["method"] == method, "invalid_client", 401)
        if method != "none":
            require(secrets.compare_digest(hashed(secret), client["secret"]), "invalid_client", 401)
        return client

    def exchange(self, p, auth):
        client = self.identify(p, auth)
        require(p.get("resource") == self.resource, "invalid_target")
        refresh = p.get("grant_type") == "refresh_token"
        if not refresh:
            require(p.get("grant_type") == "authorization_code", "unsupported_grant_type")
            code = self.take(self.codes, p.get("code", ""), "invalid_grant")
            require(code["client"] == client["id"] and code["uri"] == p.get("redirect_uri") and
                    secrets.compare_digest(code["challenge"], challenge_for(p.get("code_verifier", ""))),
                    "invalid_grant")
        stamp = int(time.time())
        access = ticket("tfat_")
        next_refresh = ticket("tfrt_") if client["refresh"] else None
        with self.db() as db:
            self.cleanup(db)
            if refresh:
                old = hashed(p.get("refresh_token", ""))
                reused = db.execute("SELECT family FROM spent WHERE hash=?", (old,)).fetchone()
                if reused:
                    db.execute("DELETE FROM grants WHERE id=? AND client=?", (reused[0], client["id"]))
                    db.commit()  # A replay invalidates the entire family, even on the error path.
                    raise OAuthError("invalid_grant")
                row = db.execute("SELECT * FROM grants WHERE refresh=? AND client=? AND audience=?",
                                 (old, client["id"], self.resource)).fetchone()
                require(row and next_refresh, "invalid_grant")
                family, scopes = row["id"], row["scopes"].split()
                if p.get("scope"):
                    requested = scope_list(p["scope"])
                    require(set(requested) <= set(scopes), "invalid_scope")
                    scopes = requested
                db.execute("INSERT INTO spent VALUES(?,?)", (old, family))
                expires = row["expires"]
            else:
                require(db.execute("SELECT count(*) FROM grants").fetchone()[0] < 64,
                        "temporarily_unavailable", 429)
                family, scopes = uid("grant"), code["scopes"]
                expires = stamp + (GRANT_SECONDS if next_refresh else ACCESS_SECONDS)
                db.execute("INSERT INTO grants(id,client,created,audience,expires) VALUES(?,?,?,?,?)",
                           (family, client["id"], now(), self.resource, expires))
            until = min(expires, stamp + ACCESS_SECONDS)
            db.execute("UPDATE grants SET scopes=?, access=?, until=?, refresh=? WHERE id=?",
                       (" ".join(scopes), hashed(access), until, hashed(next_refresh) if next_refresh else None, family))
        result = dict(access_token=access, token_type="Bearer", expires_in=until - stamp, scope=" ".join(scopes))
        if next_refresh:
            result["refresh_token"] = next_refresh
        return result

    def revoke(self, p, auth):
        client = self.identify(p, auth)
        require(p.get("token"))
        value = hashed(p["token"])
        with self.db() as db:
            db.execute("DELETE FROM grants WHERE client=? AND (access=? OR refresh=?)", (client["id"], value, value))

    def principal(self, token):
        require_valid = "访问令牌无效或已过期"
        check(re.fullmatch(r"tfat_[a-zA-Z0-9_-]{43}", token), require_valid, 401)
        with self.db() as db:
            grant = db.execute("SELECT g.id,c.name,g.scopes FROM grants g JOIN clients c ON c.id=g.client "
                               "WHERE access=? AND until>? AND audience=?",
                               (hashed(token), time.time(), self.resource)).fetchone()
        check(grant, require_valid, 401)
        return dict(id=grant["id"], name=grant["name"], scopes=grant["scopes"].split())
