"""OAuth 2.1 authorization server for MCP connectors (claude.ai, Claude Desktop, Claude Code).

A connector cannot be handed a header: adding it must open a sign-in page and, once the person
has authenticated, register the token on its own. That is the OAuth authorization-code flow with
PKCE, which is all this module implements:

    1. the client discovers us through `/.well-known/oauth-protected-resource` (pointed to by the
       `WWW-Authenticate` of a 401 from `/mcp`) and `/.well-known/oauth-authorization-server`;
    2. it registers itself (`POST /oauth/register`, RFC 7591) -- public client, no secret;
    3. it sends the browser to `GET /oauth/authorize`, which shows the sign-in form; the person
       signs in with the same username + password as the portal (database users or the master);
    4. the browser goes back to the client's redirect URI with a one-shot `code`;
    5. the client trades it, with its PKCE verifier, at `POST /oauth/token` for an access token --
       an ordinary 12 h *session token* (see `passwords.py`), so every service validates it like
       any other -- and a rotating refresh token that does not expire.

Passwords are checked by the same code as `POST /login/password` (attempt limits included). Codes and
refresh tokens are stored hashed. Presenting a refresh token that was already rotated ends its
connection. Request bodies are size-limited. Any client may register (the point is that every MCP provider can connect); the sign-in page
names the host the browser will return to, and `OAUTH_REDIRECT_ALLOWLIST` can restrict it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timezone
from html import escape
from typing import Any
from urllib.parse import SplitResult, parse_qs, unquote, urlencode, urlsplit, urlunsplit

import asyncpg
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from cerebro_auth.auth import hash_token, resolve_effective_scope
from cerebro_auth.config import Settings
from cerebro_auth.passwords import (
    SESSION_PREFIX,
    AccountLockedError,
    InvalidCredentialsError,
    authenticate_password,
    is_master_name,
    lock_account,
    mint_session,
)
from cerebro_auth.throttle import Counters, client_address, is_public

CODE_TTL_SECONDS = 60
# Clients that hold no connection. When full, the oldest gives way to the new one.
MAX_CLIENTS = 1000
MAX_BODY_BYTES = 16 * 1024
MAX_REDIRECT_URIS = 10
MAX_REDIRECT_URI_LENGTH = 2000
# Two requests sharing one refresh token within this window are taken for a retry, not a theft.
REUSE_GRACE_SECONDS = 30
USED_TOKEN_RETENTION_DAYS = 90

_registrations = Counters()
MCP_PATH = "/mcp"
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}


# --------------------------------------------------------------------------- helpers


def public_base(request: Request, settings: Settings) -> str:
    """Externally visible base URL of the gateway (what clients must be told)."""
    if settings.public_url.strip():
        return settings.public_url.strip().rstrip("/")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto.split(',')[0].strip()}://{host.split(',')[0].strip()}"


def _api_base(request: Request, settings: Settings) -> str:
    # The gateway exposes this service under /api/auth (the prefix is stripped before it gets here).
    return f"{public_base(request, settings)}/api/auth"


def _allowlist(settings: Settings) -> list[str]:
    return [p.strip() for p in settings.oauth_redirect_allowlist.split(",") if p.strip()]


def _is_loopback(uri: str) -> bool:
    parts = urlsplit(uri)
    return parts.scheme == "http" and (parts.hostname or "") in _LOOPBACK_HOSTS


_FORBIDDEN_SCHEMES = {"javascript", "data", "file", "vbscript", "about", "blob", "ftp", "ws", "wss"}


def _parse_redirect(uri: str) -> SplitResult | None:
    """The parts of a redirect URI that cannot be mistaken for another destination: printable
    ASCII without spaces or backslashes, no userinfo (`https://claude.ai@elsewhere`), no
    percent-encoded host and a valid port."""
    if not uri.isascii() or any(c <= " " or c == "\\" or c == "\x7f" for c in uri):
        return None
    try:
        parts = urlsplit(uri)
        parts.port  # noqa: B018 - raises on a port that is not a number in range
    except ValueError:
        return None
    if "@" in parts.netloc or "%" in parts.netloc:
        return None
    return parts


def _matches_entry(entry: str, parts: SplitResult) -> bool:
    """Whether a URI falls under one allowlist entry: same scheme, the very same host and port,
    and a path at or below the entry's (by whole segments). An entry with no host and no path
    (`cursor://`) allows the whole scheme; a loopback entry with no port allows any."""
    try:
        allowed = urlsplit(entry)
        allowed_port = allowed.port
    except ValueError:
        return False
    if not allowed.scheme or allowed.scheme != parts.scheme:
        return False
    if not allowed.netloc and allowed.path in ("", "/"):
        return allowed.scheme not in ("http", "https")
    if (allowed.hostname or "") != (parts.hostname or ""):
        return False
    default = {"https": 443, "http": 80}.get(parts.scheme)
    any_port = allowed_port is None and parts.scheme == "http" and allowed.hostname in _LOOPBACK_HOSTS
    if not any_port and (allowed_port or default) != (parts.port or default):
        return False
    if any(unquote(segment) in (".", "..") for segment in parts.path.split("/")):
        return False
    prefix = allowed.path.rstrip("/")
    if allowed.path.endswith("/") and prefix:
        return parts.path.startswith(prefix + "/")
    return not prefix or parts.path == prefix or parts.path.startswith(prefix + "/")


def redirect_uri_allowed(settings: Settings, uri: str) -> bool:
    """Any MCP client may register (the connection is meant to work with every provider), as
    long as its redirect is one a browser can safely hand a code to: https, a loopback address
    over http (CLI tools, RFC 8252), or an app's own scheme (`cursor://`, `vscode://`...).
    `OAUTH_REDIRECT_ALLOWLIST` (comma-separated), when set, narrows that further. Checked at
    registration and again at authorization."""
    parts = _parse_redirect(uri)
    if parts is None:
        return False
    scheme = parts.scheme.lower()
    if not scheme or "#" in uri or scheme in _FORBIDDEN_SCHEMES:
        return False
    if scheme in ("http", "https"):
        if not parts.hostname or (scheme == "http" and not _is_loopback(uri)):
            return False
    allow = _allowlist(settings)
    return not allow or any(_matches_entry(entry, parts) for entry in allow)


def redirect_destination(uri: str) -> str:
    """What the sign-in page says the browser returns to: the host alone. An app's own scheme
    names no host that could be checked, so the scheme is shown."""
    parts = urlsplit(uri)
    if parts.scheme not in ("http", "https"):
        return f"an app on your device ({parts.scheme}: link)"
    host = parts.hostname or ""
    host = f"[{host}]" if ":" in host else host
    if parts.port and parts.port != {"https": 443, "http": 80}[parts.scheme]:
        host = f"{host}:{parts.port}"
    return f"{host} (this computer)" if _is_loopback(uri) else host


def _same_redirect(registered: str, requested: str) -> bool:
    """Exact match, except that loopback redirects may differ in port (RFC 8252 section 7.3)."""
    if registered == requested:
        return True
    if _is_loopback(registered) and _is_loopback(requested):
        a, b = urlsplit(registered), urlsplit(requested)
        return (a.hostname, a.path, a.query) == (b.hostname, b.path, b.query)
    return False


def _verify_pkce(verifier: str, challenge: str) -> bool:
    if not (43 <= len(verifier) <= 128):
        return False
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return hmac.compare_digest(digest, challenge)


def _json(data: dict[str, Any], status: int = 200) -> JSONResponse:
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store", "Pragma": "no-cache"})


def _oauth_error(error: str, description: str = "", status: int = 400) -> JSONResponse:
    body = {"error": error}
    if description:
        body["error_description"] = description
    return _json(body, status)


async def _read_body(request: Request) -> bytes | None:
    """The request body, or `None` once it exceeds `MAX_BODY_BYTES` (the rest is not read)."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            return None
    return bytes(body)


async def _form(request: Request) -> dict[str, str] | None:
    raw = await _read_body(request)
    if raw is None:
        return None
    return {k: v[0] for k, v in parse_qs(raw.decode("utf-8", errors="replace"), keep_blank_values=True).items()}


def _too_large() -> JSONResponse:
    return _oauth_error("invalid_request", "request body too large", 413)


# Same drawing as the portal's public/logo.svg.
_LOGO = (
    '<svg viewBox="0 0 96 96" width="44" height="44" aria-hidden="true"><defs><linearGradient id="g" x1="20" y1="20'
    '" x2="76" y2="76" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#60a5fa"/><stop offset="1" stop-'
    'color="#2563eb"/></linearGradient></defs><rect width="96" height="96" rx="24" fill="#0f172a"/><g fill="url(#g)'
    '"><rect x="20" y="20" width="17" height="17" rx="4"/><rect x="39.5" y="20" width="17" height="17" rx="4"/><rec'
    't x="59" y="20" width="17" height="17" rx="4"/><rect x="20" y="39.5" width="17" height="17" rx="4"/><rect x="2'
    '0" y="59" width="17" height="17" rx="4"/><rect x="39.5" y="59" width="17" height="17" rx="4"/><rect x="59" y="'
    '59" width="17" height="17" rx="4"/></g><circle cx="48" cy="48" r="8.5" fill="#f8fafc"/></svg>'
)

_STYLE = """
:root{--bg:#f1f5f9;--card:#fff;--fg:#0f172a;--muted:#64748b;--border:#e2e8f0;--brand:#2563eb;--brand-fg:#fff;--field:#fff;--danger:#dc2626;--danger-bg:#fef2f2}
@media (prefers-color-scheme:dark){:root{--bg:#0b1220;--card:#111a2e;--fg:#cdd6e2;--muted:#94a3b8;--border:#233049;--brand:#3b82f6;--field:#0b1220;--danger:#f87171;--danger-bg:#2a1518}}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:16px;background:radial-gradient(900px 500px at 15% -10%,#2563eb22,transparent),radial-gradient(700px 400px at 110% 110%,#60a5fa1f,transparent),var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.card{width:100%;max-width:380px;background:var(--card);border:1px solid var(--border);border-radius:16px;padding:28px 26px;box-shadow:0 10px 30px #0f172a14}
.brand{display:flex;flex-direction:column;align-items:center;text-align:center;gap:10px;margin-bottom:20px}
.brand h1{margin:0;font-size:1.2rem;font-weight:650}
.brand p{margin:0;color:var(--muted);font-size:.86rem}
.brand b{color:var(--fg);font-weight:600}
label{display:block;font-size:.8rem;font-weight:550;margin-bottom:14px}
input[type=text],input[type=password]{display:block;width:100%;margin-top:6px;padding:.62rem .75rem;font:inherit;color:var(--fg);background:var(--field);border:1px solid var(--border);border-radius:10px;outline:none}
input:focus{border-color:var(--brand);box-shadow:0 0 0 3px #2563eb33}
button{display:block;width:100%;padding:.65rem;font:inherit;font-weight:600;border:0;border-radius:10px;background:var(--brand);color:var(--brand-fg);cursor:pointer}
button:hover{filter:brightness(1.08)}
button.link{background:none;color:var(--muted);font-weight:500;font-size:.84rem;margin-top:10px;padding:.35rem}
button.link:hover{color:var(--fg);filter:none}
.err{margin:0 0 14px;padding:.55rem .75rem;font-size:.84rem;color:var(--danger);background:var(--danger-bg);border-radius:10px}
.who{display:flex;align-items:center;gap:12px;padding:12px;margin-bottom:14px;border:1px solid var(--border);border-radius:12px}
.avatar{flex:none;width:38px;height:38px;border-radius:50%;display:grid;place-items:center;background:var(--brand);color:var(--brand-fg);font-weight:650;text-transform:uppercase}
.who small{display:block;color:var(--muted);font-size:.74rem}
.who strong{font-size:.95rem;word-break:break-all}
.note{margin:14px 0 0;text-align:center;color:var(--muted);font-size:.74rem}
[hidden]{display:none!important}
"""

_SCRIPT = """
(function(){
  var KEY='cerebro.session', root=document.getElementById('c');
  var confirmBox=document.getElementById('confirm'), form=document.getElementById('signin');
  function show(which){confirmBox.hidden=which!=='confirm';form.hidden=which!=='signin';
    var f=form.querySelector('input[name=username]'); if(which==='signin'&&f)f.focus();}
  var s=null;
  try{ if(root.dataset.ignore!=='1'){ s=JSON.parse(localStorage.getItem(KEY)||'null'); } }catch(e){s=null}
  if(s&&s.token&&s.name&&Date.parse(s.expires_at)>Date.now()){
    document.getElementById('who').textContent=s.name;
    document.getElementById('avatar').textContent=s.name.charAt(0);
    confirmBox.querySelector('input[name=session_token]').value=s.token;
    show('confirm');
  } else { show('signin'); }
  document.getElementById('other').addEventListener('click',function(){
    confirmBox.querySelector('input[name=session_token]').value=''; show('signin'); });
})();
"""


def _login_page(
    client_name: str, redirect_host: str, fields: dict[str, str], nonce: str, error: str = "", ignore_session: bool = False
) -> str:
    hidden = "".join(
        f'<input type="hidden" name="{escape(k)}" value="{escape(v, quote=True)}">' for k, v in fields.items()
    )
    err = f'<p class="err" role="alert">{escape(error)}</p>' if error else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><title>Connect to cerebro</title>
<style nonce="{nonce}">{_STYLE}</style></head>
<body><main class="card" id="c" data-ignore="{1 if ignore_session else 0}">
<div class="brand">{_LOGO}<h1>Connect to cerebro</h1>
<p><b>{escape(client_name)}</b> (returns to <b>{escape(redirect_host)}</b>) wants to use your memory, documents, flows and projects.</p></div>
{err}
<form method="post" id="confirm" hidden>{hidden}
<input type="hidden" name="session_token" value="">
<div class="who"><span class="avatar" id="avatar"></span><div><small>Signed in as</small><strong id="who"></strong></div></div>
<button type="submit">Confirm connection</button>
<button type="button" class="link" id="other">Use another account</button>
</form>
<form method="post" id="signin">{hidden}
<label>Username<input type="text" name="username" autocomplete="username" required></label>
<label>Password<input type="password" name="password" autocomplete="current-password" required></label>
<button type="submit">Sign in and connect</button>
</form>
<p class="note">You can revoke this connection at any time from the portal.</p>
</main><script nonce="{nonce}">{_SCRIPT}</script></body></html>"""


def _page(html: str, redirect_uri: str, nonce: str, status: int = 200) -> HTMLResponse:
    # Browsers apply `form-action` to the redirect that follows the form post as well, so the
    # (already validated) origin of the client's redirect URI has to be allowed explicitly.
    parts = urlsplit(redirect_uri)
    origin = f"{parts.scheme}://{parts.netloc}" if parts.scheme in ("http", "https") else f"{parts.scheme}:"
    return HTMLResponse(
        html,
        status_code=status,
        headers={
            "Content-Security-Policy": (
                f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
                f"form-action 'self' {origin}; frame-ancestors 'none'; base-uri 'none'"
            ),
            "Cache-Control": "no-store",
            "X-Frame-Options": "DENY",
        },
    )


async def session_identity(pool: asyncpg.Pool, token: str) -> tuple[str, bool] | None:
    """Who a *portal session token* belongs to, as `(user_name, is_master)`; `None` if the token
    is not a live session opened in the portal. CLI, connector (MCP) and service tokens do not
    qualify: none of them may be turned into a new connection by pasting it into this page."""
    if not token:
        return None
    resolved = await resolve_effective_scope(pool, hash_token(token))
    if resolved is None:
        return None
    row = await pool.fetchrow(
        "SELECT name, user_id FROM api_tokens WHERE token_hash = $1 AND name LIKE $2 AND origin = 'portal'",
        hash_token(token),
        f"{SESSION_PREFIX}%",
    )
    if row is None:
        return None
    if row["user_id"] is not None:
        return resolved.name, False
    # The master has no user row: the name is embedded in the token's own (session:<user>:<hex>).
    return row["name"][len(SESSION_PREFIX) :].rsplit(":", 1)[0], True


# --------------------------------------------------------------------------- router


def build_router(get_pool: Any, settings: Settings) -> APIRouter:
    router = APIRouter()

    def pool_of(request: Request) -> asyncpg.Pool:
        return get_pool(request)

    # ------------------------------------------------------------ discovery

    @router.get("/.well-known/oauth-authorization-server", include_in_schema=False)
    @router.get("/.well-known/oauth-authorization-server/{rest:path}", include_in_schema=False)
    async def as_metadata(request: Request, rest: str = ""):
        base, api = public_base(request, settings), _api_base(request, settings)
        return _json(
            {
                "issuer": base,
                "authorization_endpoint": f"{api}/oauth/authorize",
                "token_endpoint": f"{api}/oauth/token",
                "registration_endpoint": f"{api}/oauth/register",
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code", "refresh_token"],
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["none"],
            }
        )

    @router.get("/.well-known/oauth-protected-resource", include_in_schema=False)
    @router.get("/.well-known/oauth-protected-resource/{rest:path}", include_in_schema=False)
    async def resource_metadata(request: Request, rest: str = ""):
        base = public_base(request, settings)
        return _json(
            {
                "resource": f"{base}{MCP_PATH}",
                "authorization_servers": [base],
                "bearer_methods_supported": ["header"],
            }
        )

    # ------------------------------------------------------------ registration

    @router.post("/oauth/register", include_in_schema=False)
    async def register(request: Request):
        client = client_address(request, settings)
        if is_public(client):
            wait = _registrations.wait(client)
            if wait:
                return _oauth_error("temporarily_unavailable", f"too many registrations, try again in {wait} seconds", 429)
            _registrations.add(client, settings.max_registrations_per_address_per_hour, 3600)
        raw = await _read_body(request)
        if raw is None:
            return _too_large()
        try:
            body = json.loads(raw or b"{}")
        except (ValueError, RecursionError):
            return _oauth_error("invalid_client_metadata", "body must be JSON")
        uris = body.get("redirect_uris") if isinstance(body, dict) else None
        if not isinstance(uris, list) or not uris or not all(isinstance(u, str) for u in uris):
            return _oauth_error("invalid_redirect_uri", "redirect_uris is required")
        if len(uris) > MAX_REDIRECT_URIS or any(len(u) > MAX_REDIRECT_URI_LENGTH for u in uris):
            return _oauth_error(
                "invalid_redirect_uri",
                f"at most {MAX_REDIRECT_URIS} redirect URIs of {MAX_REDIRECT_URI_LENGTH} characters each",
            )
        bad = [u for u in uris if not redirect_uri_allowed(settings, u)]
        if bad:
            return _oauth_error("invalid_redirect_uri", f"redirect URI not allowed: {bad[0]}")
        name = str(body.get("client_name") or "MCP client")[:100]
        client_id = secrets.token_urlsafe(24)
        pool = pool_of(request)
        # Registration is open, so keep the table bounded: clients that never completed a
        # sign-in disappear after a day, and only the newest MAX_CLIENTS of those are kept.
        # A client with a connection (or a code being exchanged) is never removed.
        await pool.execute(
            """
            WITH unused AS (
                SELECT c.client_id, c.created_at FROM oauth_clients c
                WHERE NOT EXISTS (SELECT 1 FROM oauth_refresh_tokens r WHERE r.client_id = c.client_id)
                  AND NOT EXISTS (SELECT 1 FROM oauth_codes k WHERE k.client_id = c.client_id AND k.expires_at > now())
            )
            DELETE FROM oauth_clients WHERE client_id IN (
                SELECT client_id FROM unused WHERE created_at < now() - interval '1 day'
                UNION
                (SELECT client_id FROM unused ORDER BY created_at DESC OFFSET $1)
            )
            """,
            MAX_CLIENTS - 1,
        )
        await pool.execute(
            "INSERT INTO oauth_clients (client_id, client_name, redirect_uris) VALUES ($1, $2, $3::jsonb)",
            client_id,
            name,
            json.dumps(uris),
        )
        return _json(
            {
                "client_id": client_id,
                "client_name": name,
                "redirect_uris": uris,
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
            },
            201,
        )

    # ------------------------------------------------------------ authorize

    async def _load_client(pool: asyncpg.Pool, client_id: str) -> dict[str, Any] | None:
        row = await pool.fetchrow(
            "SELECT client_id, client_name, redirect_uris FROM oauth_clients WHERE client_id = $1", client_id
        )
        if row is None:
            return None
        uris = row["redirect_uris"]
        if isinstance(uris, str):  # asyncpg does not decode jsonb
            uris = json.loads(uris)
        return {"client_id": row["client_id"], "client_name": row["client_name"] or "MCP client", "redirect_uris": uris}

    def _validate(params: dict[str, str], client: dict[str, Any] | None) -> str | None:
        if client is None:
            return "unknown client_id"
        requested = params.get("redirect_uri", "")
        if not any(_same_redirect(r, requested) for r in client["redirect_uris"]):
            return "redirect_uri does not match the registered one"
        # Again, not only at registration: the client may predate the current rules.
        if not redirect_uri_allowed(settings, requested):
            return "redirect_uri is not allowed by this server"
        return None

    def _redirect_back(redirect_uri: str, **query: str) -> RedirectResponse:
        parts = urlsplit(redirect_uri)
        existing = parts.query + "&" if parts.query else ""
        url = urlunsplit(parts._replace(query=existing + urlencode({k: v for k, v in query.items() if v})))
        return RedirectResponse(url, status_code=302, headers={"Cache-Control": "no-store"})

    @router.get("/oauth/authorize", include_in_schema=False)
    async def authorize_form(request: Request):
        q = dict(request.query_params)
        client = await _load_client(pool_of(request), q.get("client_id", ""))
        problem = _validate(q, client)
        if problem:  # never redirect to an unvalidated URI
            return _oauth_error("invalid_request", problem)
        if q.get("response_type") != "code":
            return _redirect_back(q["redirect_uri"], error="unsupported_response_type", state=q.get("state", ""))
        if not q.get("code_challenge") or q.get("code_challenge_method", "S256") != "S256":
            return _redirect_back(
                q["redirect_uri"], error="invalid_request", error_description="PKCE with S256 is required", state=q.get("state", "")
            )
        fields = {k: q.get(k, "") for k in ("client_id", "redirect_uri", "state", "code_challenge")}
        host = redirect_destination(q["redirect_uri"])
        nonce = secrets.token_urlsafe(16)
        return _page(_login_page(client["client_name"], host, fields, nonce), q["redirect_uri"], nonce)

    @router.post("/oauth/authorize", include_in_schema=False)
    async def authorize_submit(request: Request):
        pool = pool_of(request)
        f = await _form(request)
        if f is None:
            return _too_large()
        client = await _load_client(pool, f.get("client_id", ""))
        problem = _validate(f, client)
        if problem or not f.get("code_challenge"):
            return _oauth_error("invalid_request", problem or "missing code_challenge")
        fields = {k: f.get(k, "") for k in ("client_id", "redirect_uri", "state", "code_challenge")}
        host = redirect_destination(f["redirect_uri"])

        def again(message: str, status: int, ignore_session: bool) -> HTMLResponse:
            nonce = secrets.token_urlsafe(16)
            html = _login_page(client["client_name"], host, fields, nonce, message, ignore_session)
            return _page(html, f["redirect_uri"], nonce, status)

        if f.get("session_token"):
            # "Confirm connection": the person is already signed in to the portal (same origin).
            identity = await session_identity(pool, f["session_token"])
            if identity is None:
                return again(
                    "This session cannot confirm a connection: it has expired or was not opened in the portal "
                    "(CLI and connector tokens are not accepted). Please sign in again.",
                    401,
                    True,
                )
            user_name, master = identity
        else:
            try:
                row, master = await authenticate_password(
                    pool,
                    settings,
                    f.get("username", ""),
                    f.get("password", ""),
                    client_address(request, settings),
                )
            except AccountLockedError as exc:
                return again(f"Too many failed attempts, try again in {exc.retry_after} seconds.", 429, True)
            except InvalidCredentialsError:
                return again("Invalid username or password.", 401, True)
            user_name = row["name"]

        code = secrets.token_urlsafe(32)
        await pool.execute("DELETE FROM oauth_codes WHERE expires_at < now()")
        await pool.execute(
            """
            INSERT INTO oauth_codes (code_hash, client_id, redirect_uri, code_challenge, user_name, is_master, expires_at)
            VALUES ($1, $2, $3, $4, $5, $6, now() + make_interval(secs => $7))
            """,
            hash_token(code),
            client["client_id"],
            f["redirect_uri"],
            f["code_challenge"],
            user_name,
            master,
            float(CODE_TTL_SECONDS),
        )
        return _redirect_back(f["redirect_uri"], code=code, state=f.get("state", ""))

    # ------------------------------------------------------------ token

    async def _end_reused_connection(conn: asyncpg.Connection, refresh_hash: str) -> None:
        """A rotated refresh token came back: somebody else holds a copy of the connection,
        and there is no telling who is who. End it (the person connects again)."""
        used = await conn.fetchrow(
            """
            SELECT connection_id, used_at < now() - make_interval(secs => $2) AS stale
            FROM oauth_used_refresh_tokens WHERE token_hash = $1
            """,
            refresh_hash,
            float(REUSE_GRACE_SECONDS),
        )
        if used is None or not used["stale"]:
            return
        await conn.execute(
            """
            UPDATE api_tokens SET revoked_at = now() WHERE revoked_at IS NULL AND token_hash IN
                (SELECT session_token_hash FROM oauth_refresh_tokens WHERE connection_id = $1)
            """,
            used["connection_id"],
        )
        await conn.execute("DELETE FROM oauth_refresh_tokens WHERE connection_id = $1", used["connection_id"])

    async def _issue(
        conn: asyncpg.Connection, client_id: str, user_name: str, master: bool, previous: asyncpg.Record | None = None
    ) -> JSONResponse | None:
        """New access session + refresh token; `previous` is the refresh token being rotated."""
        if master:
            if not is_master_name(settings, user_name):
                return None
            row = {"id": None, "name": user_name, "access_level": "admin"}
        else:
            row = await conn.fetchrow(
                "SELECT id, name, access_level FROM users WHERE name = $1 AND revoked_at IS NULL", user_name
            )
            if row is None:
                return None
        session = await mint_session(conn, settings, row, master, origin="mcp")
        refresh = secrets.token_urlsafe(48)
        await conn.execute(
            """
            INSERT INTO oauth_refresh_tokens
                (token_hash, client_id, user_name, is_master, expires_at, session_token_hash, connection_id, created_at)
            VALUES ($1, $2, $3, $4, NULL, $5, COALESCE($6, gen_random_uuid()), COALESCE($7, now()))
            """,
            hash_token(refresh),
            client_id,
            user_name,
            master,
            hash_token(session["token"]),
            previous["connection_id"] if previous else None,
            previous["created_at"] if previous else None,
        )
        if previous and previous["session_token_hash"]:
            # One live access session per connection: closing it must leave nothing behind.
            await conn.execute(
                "UPDATE api_tokens SET expires_at = now() WHERE token_hash = $1 AND expires_at > now()",
                previous["session_token_hash"],
            )
        expires_in = max(1, int((session["expires_at"] - datetime.now(timezone.utc)).total_seconds()))
        return _json(
            {
                "access_token": session["token"],
                "token_type": "Bearer",
                "expires_in": expires_in,
                "refresh_token": refresh,
            }
        )

    @router.post("/oauth/token", include_in_schema=False)
    async def token(request: Request):
        pool = pool_of(request)
        f = await _form(request)
        if f is None:
            return _too_large()
        grant = f.get("grant_type")

        if grant == "authorization_code":
            code_hash = hash_token(f.get("code", ""))
            async with pool.acquire() as conn, conn.transaction():
                owner = await conn.fetchrow("SELECT user_name, is_master FROM oauth_codes WHERE code_hash = $1", code_hash)
                if owner is not None:
                    await lock_account(conn, owner["user_name"], owner["is_master"])
                # Single use: the delete is what consumes the code.
                row = await conn.fetchrow(
                    """
                    DELETE FROM oauth_codes WHERE code_hash = $1 AND expires_at > now()
                    RETURNING client_id, redirect_uri, code_challenge, user_name, is_master
                    """,
                    code_hash,
                )
                if row is None:
                    return _oauth_error("invalid_grant", "code is invalid, expired or already used")
                if row["client_id"] != f.get("client_id") or row["redirect_uri"] != f.get("redirect_uri"):
                    return _oauth_error("invalid_grant", "client_id or redirect_uri does not match the authorization request")
                if not _verify_pkce(f.get("code_verifier", ""), row["code_challenge"]):
                    return _oauth_error("invalid_grant", "code_verifier does not match the code_challenge")
                issued = await _issue(conn, row["client_id"], row["user_name"], row["is_master"])
                return issued or _oauth_error("invalid_grant", "the account is no longer valid")

        if grant == "refresh_token":
            refresh_hash = hash_token(f.get("refresh_token", ""))
            async with pool.acquire() as conn, conn.transaction():
                owner = await conn.fetchrow(
                    """
                    SELECT user_name, is_master FROM oauth_refresh_tokens WHERE token_hash = $1
                    UNION ALL
                    SELECT user_name, is_master FROM oauth_used_refresh_tokens WHERE token_hash = $1
                    LIMIT 1
                    """,
                    refresh_hash,
                )
                if owner is not None:
                    await lock_account(conn, owner["user_name"], owner["is_master"])
                # Rotation: the old refresh token dies with the exchange.
                row = await conn.fetchrow(
                    """
                    DELETE FROM oauth_refresh_tokens WHERE token_hash = $1 AND (expires_at IS NULL OR expires_at > now())
                    RETURNING client_id, user_name, is_master, session_token_hash, connection_id, created_at
                    """,
                    refresh_hash,
                )
                if row is None:
                    await _end_reused_connection(conn, refresh_hash)
                    return _oauth_error("invalid_grant", "refresh token is invalid or already used")
                if row["session_token_hash"] and await conn.fetchval(
                    "SELECT 1 FROM api_tokens WHERE token_hash = $1 AND (revoked_at IS NOT NULL OR disabled_at IS NOT NULL)",
                    row["session_token_hash"],
                ):
                    # The connection was ended on purpose (token revoked or switched off, password changed).
                    return _oauth_error("invalid_grant", "the connection was revoked")
                if f.get("client_id") and f["client_id"] != row["client_id"]:
                    return _oauth_error("invalid_grant", "refresh token was issued to another client")
                issued = await _issue(conn, row["client_id"], row["user_name"], row["is_master"], row)
                if issued is not None:
                    await conn.execute(
                        "INSERT INTO oauth_used_refresh_tokens (token_hash, connection_id, user_name, is_master) "
                        "VALUES ($1, $2, $3, $4)",
                        refresh_hash,
                        row["connection_id"],
                        row["user_name"],
                        row["is_master"],
                    )
                    await conn.execute(
                        "DELETE FROM oauth_used_refresh_tokens WHERE used_at < now() - make_interval(days => $1)",
                        USED_TOKEN_RETENTION_DAYS,
                    )
                return issued or _oauth_error("invalid_grant", "the account is no longer valid")

        return _oauth_error("unsupported_grant_type")

    return router
