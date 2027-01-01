"""Endpoints of the two-way connections: the administrator's integrations, and each person's accounts.

An integration (client id and credential) is an administrator's; what each person connects is theirs
alone. Administrators see how many accounts are connected and nothing about them.
"""


import hashlib
import json
import secrets
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import UUID

import asyncpg
import httpx
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, status
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from cerebro_calendar import integrations, oauth, providers, secretbox
from cerebro_calendar.auth import Principal, require_read, require_write
from cerebro_calendar.config import Settings
from cerebro_calendar.fetcher import MAX_URL_CHARS, FetchError, normalize_url
from cerebro_calendar.remote.base import AuthError, ProviderError
from cerebro_calendar.remote.caldav import CalDav
from cerebro_calendar.sync import Busy, Syncer

STATE_MINUTES = 10
MAX_CONNECTIONS = 20
GRAPH_ME_CALENDAR = "https://graph.microsoft.com/v1.0/me/calendar"

Provider = Literal["google", "microsoft", "caldav"]
OAuthProvider = Literal["google", "microsoft"]


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00-\x1f]+$")]
Secret = Annotated[str, StringConstraints(min_length=1, max_length=1000, pattern=r"^[^\x00-\x1f]+$")]
Tenant = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        max_length=100,
        pattern=r"^(common|organizations|consumers|[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+)$",
    ),
]


class IntegrationIn(In):
    client_id: Text = Field(description="Client id (Google) or application id (Microsoft).")
    client_secret: Secret | None = Field(
        default=None, description="Client secret. Stored encrypted, never returned; kept when not given."
    )
    secret_expires_on: date | None = Field(
        default=None, description="When the secret expires, to be warned before. Null forgets it."
    )
    tenant: Tenant | None = Field(
        default=None, description="Microsoft: `common` (default), `organizations`, `consumers`, or the directory id."
    )
    credential_type: Literal["secret", "certificate"] | None = Field(
        default=None, description="Microsoft: `certificate` (default) or `secret`. Google uses a secret."
    )


class StartIn(In):
    provider: OAuthProvider = Field(description="Which account to connect.")


class CompleteIn(In):
    callback_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=8000)] | None = Field(
        default=None, description="The whole address the browser landed on, pasted. Instead of `code` and `state`."
    )
    code: Annotated[str, StringConstraints(max_length=4000)] | None = Field(default=None, description="The `code` the provider returned.")
    state: Annotated[str, StringConstraints(max_length=200)] | None = Field(default=None, description="The `state` the provider returned.")


class CalDavIn(In):
    server_url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_URL_CHARS)] = Field(
        description="Server address, such as https://caldav.icloud.com."
    )
    username: Text = Field(description="User name (for iCloud, the Apple Account address).")
    password: Secret = Field(description="App password. Stored encrypted, never returned.")


class RemoteCalendarIn(In):
    remote_id: Annotated[str, StringConstraints(min_length=1, max_length=MAX_URL_CHARS)] = Field(
        description="`remote_id` of one of the account's calendars."
    )
    sync_mode: Literal["two_way", "read_only"] | None = Field(
        default=None, description="`two_way` or `read_only`. Two-way when the account can write it, if not given."
    )
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = Field(
        default=None, description="Name in cerebro; the provider's when missing."
    )
    color: Annotated[str, StringConstraints(to_lower=True, pattern=r"^#[0-9a-fA-F]{6}$")] | None = Field(
        default=None, description="Colour as `#rrggbb`; the provider's when missing."
    )


class CertificateOut(BaseModel):
    fingerprint: str
    expires_on: date | None


class IntegrationOut(BaseModel):
    provider: Provider
    name: str
    setup_needed: bool
    configured: bool
    state: Literal["not_configured", "incomplete", "ready", "expiring", "expired", "unavailable"]
    client_id: str | None
    tenant: str | None
    credential_type: Literal["secret", "certificate"] | None
    has_secret: bool
    secret_expires_on: date | None
    certificate: CertificateOut | None
    pending_certificate: CertificateOut | None
    expires_on: date | None
    expires_in_days: int | None
    warning: str | None
    connected_accounts: int
    accounts_to_reconnect: int
    redirect_uri: str | None
    redirect_mode: Literal["auto", "paste"] | None
    setup_docs: str


class IntegrationList(BaseModel):
    items: list[IntegrationOut]
    encryption_ready: bool


class ProviderOut(BaseModel):
    provider: Provider
    name: str
    available: bool
    connect: Literal["oauth", "password"]
    redirect_mode: Literal["auto", "paste"] | None


class ProviderList(BaseModel):
    items: list[ProviderOut]


class ConnectionOut(BaseModel):
    id: UUID
    provider: Provider
    account: str
    server_host: str | None
    status: Literal["ok", "reauth"]
    error: str | None
    calendars: int
    created_at: datetime
    updated_at: datetime


class ConnectionList(BaseModel):
    items: list[ConnectionOut]
    total: int


class StartOut(BaseModel):
    authorization_url: str
    state: str
    redirect_uri: str
    mode: Literal["auto", "paste"]
    expires_at: datetime


class RemoteCalendarOut(BaseModel):
    remote_id: str
    name: str
    color: str | None
    writable: bool
    calendar_id: UUID | None  # the cerebro calendar, when it is synchronized already


class RemoteCalendarList(BaseModel):
    items: list[RemoteCalendarOut]


class RemovedOut(BaseModel):
    id: str
    status: str


CONNECTION_SELECT = """
    SELECT k.*, (SELECT count(*)::int FROM calendars c WHERE c.connection_id = k.id) AS calendars
    FROM connections k
"""


def owner(principal: Principal) -> UUID:
    """Connected accounts belong to a person, and hold credentials: no limited token reaches them."""
    if principal.user_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="an account is connected by a user: sign in as one")
    if principal.allowed_calendars is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="a token limited to some calendars cannot manage accounts")
    return principal.user_id


def administrator(principal: Principal) -> Principal:
    if not principal.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="only administrators set up integrations")
    return principal


def unusable(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


def state_hash(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def encrypt(settings: Settings, value: str) -> str:
    try:
        return secretbox.encrypt(settings.calendar_secret_key, value)
    except secretbox.SecretError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


def register(app: FastAPI, settings: Settings) -> None:  # noqa: C901 - one endpoint after another
    def get_pool(request: Request) -> asyncpg.Pool:
        return request.app.state.pool

    def get_syncer(request: Request) -> Syncer:
        return request.app.state.syncer

    Pool = Annotated[asyncpg.Pool, Depends(get_pool)]
    Sync = Annotated[Syncer, Depends(get_syncer)]
    Reader = Annotated[Principal, Depends(require_read)]
    Writer = Annotated[Principal, Depends(require_write)]
    ConnectionId = Annotated[UUID, Path(description="Connection id.")]
    SetupProvider = Annotated[OAuthProvider, Path(description="`google` or `microsoft`.")]

    @app.exception_handler(ProviderError)
    async def provider_failed(request: Request, exc: ProviderError) -> JSONResponse:
        # Never 401: that would mean the caller's own token.
        return JSONResponse({"detail": str(exc)}, status_code=409 if isinstance(exc, AuthError) else 502)

    @app.exception_handler(secretbox.SecretError)
    async def secret_failed(request: Request, exc: secretbox.SecretError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=503)

    async def integration_view(pool: asyncpg.Pool, provider: str) -> dict[str, Any]:
        row = await pool.fetchrow("SELECT * FROM integrations WHERE provider = $1", provider)
        counts = await pool.fetchrow(
            "SELECT count(*)::int AS accounts, count(*) FILTER (WHERE status = 'reauth')::int AS reauth "
            "FROM connections WHERE provider = $1",
            provider,
        )
        return integrations.view(settings, provider, row, counts["accounts"], counts["reauth"])

    # ---------------------------------------------------------------- administrators

    @app.get(
        "/integrations",
        response_model=IntegrationList,
        tags=["Integrations"],
        summary="List the integrations",
        description=(
            "Administrators only. Each provider with its state, the number of connected accounts (never whose, nor "
            "what they hold), the redirect address to register and when the credential expires."
        ),
    )
    async def list_integrations(pool: Pool, principal: Reader):
        administrator(principal)
        items = [await integration_view(pool, provider) for provider in integrations.PROVIDERS]
        return {"items": items, "encryption_ready": integrations.encryption_ready(settings)}

    @app.put(
        "/integrations/{provider}",
        response_model=IntegrationOut,
        tags=["Integrations"],
        summary="Set up an integration",
        description=(
            "Administrators only. Stores the client id and the credential. Microsoft uses a certificate unless "
            "`credential_type` is `secret`; the first one is generated here."
        ),
    )
    async def save_integration(provider: SetupProvider, body: IntegrationIn, pool: Pool, principal: Writer):
        administrator(principal)
        row = await pool.fetchrow("SELECT * FROM integrations WHERE provider = $1", provider)
        kind = body.credential_type or (row["credential_type"] if row else None)
        if provider == "google":
            if kind == "certificate" or body.tenant:
                raise unusable("Google takes a client id and a client secret only")
            kind = "secret"
        kind = kind or ("secret" if body.client_secret else "certificate")
        secret = encrypt(settings, body.client_secret) if body.client_secret else (row["secret_enc"] if row else None)
        if kind == "secret" and secret is None:
            raise unusable("give the client_secret")
        expires = (
            body.secret_expires_on
            if "secret_expires_on" in body.model_fields_set
            else (row["secret_expires_on"] if row and not body.client_secret else None)
        )
        tenant = (body.tenant or (row["tenant"] if row else None) or "common") if provider == "microsoft" else None
        await pool.execute(
            "INSERT INTO integrations (provider, client_id, tenant, credential_type, secret_enc, secret_expires_on, "
            "updated_by) VALUES ($1, $2, $3, $4, $5, $6, $7) ON CONFLICT (provider) DO UPDATE SET client_id = $2, "
            "tenant = $3, credential_type = $4, secret_enc = $5, secret_expires_on = $6, updated_by = $7, "
            "updated_at = now()",
            provider, body.client_id, tenant, kind, secret, expires, principal.name,
        )  # fmt: skip
        if kind == "certificate" and (row is None or row["certificate_pem"] is None):
            await new_certificate(pool, provider)
        return await integration_view(pool, provider)

    @app.delete(
        "/integrations/{provider}",
        response_model=RemovedOut,
        tags=["Integrations"],
        summary="Remove an integration",
        description=(
            "Administrators only. Forgets the client id, the secret and the certificate. Connected accounts stay, and "
            "stop synchronizing until it is set up again."
        ),
    )
    async def delete_integration(provider: SetupProvider, pool: Pool, principal: Writer):
        administrator(principal)
        await pool.execute("DELETE FROM integrations WHERE provider = $1", provider)
        return {"id": provider, "status": "deleted"}

    async def new_certificate(pool: asyncpg.Pool, provider: str) -> None:
        private, certificate, expires = oauth.new_certificate()
        encrypted = encrypt(settings, private)
        await pool.execute(
            """
            UPDATE integrations SET
                private_key_enc = CASE WHEN certificate_pem IS NULL THEN $2 ELSE private_key_enc END,
                certificate_expires_on = CASE WHEN certificate_pem IS NULL THEN $4 ELSE certificate_expires_on END,
                next_private_key_enc = CASE WHEN certificate_pem IS NULL THEN NULL ELSE $2 END,
                next_certificate_pem = CASE WHEN certificate_pem IS NULL THEN NULL ELSE $3 END,
                next_certificate_expires_on = CASE WHEN certificate_pem IS NULL THEN NULL ELSE $4 END,
                certificate_pem = coalesce(certificate_pem, $3),
                updated_at = now()
            WHERE provider = $1
            """,
            provider, encrypted, certificate, expires.date(),
        )  # fmt: skip

    async def microsoft_row(pool: asyncpg.Pool) -> asyncpg.Record:
        row = await pool.fetchrow("SELECT * FROM integrations WHERE provider = 'microsoft'")
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="set up the Microsoft integration first")
        return row

    @app.post(
        "/integrations/microsoft/certificate",
        response_model=IntegrationOut,
        tags=["Integrations"],
        summary="Generate a certificate",
        description=(
            "Administrators only. A new key pair. When there is a certificate in use the new one waits as "
            "`pending_certificate` until it is uploaded to Entra and activated."
        ),
    )
    async def create_certificate(pool: Pool, principal: Writer):
        administrator(principal)
        await microsoft_row(pool)
        await new_certificate(pool, "microsoft")
        return await integration_view(pool, "microsoft")

    @app.get(
        "/integrations/microsoft/certificate",
        tags=["Integrations"],
        summary="Download the public certificate",
        description="Administrators only. The PEM file to upload to Entra. The private key never leaves the server.",
        response_class=Response,
        responses={200: {"content": {"application/x-pem-file": {}}}},
    )
    async def download_certificate(
        pool: Pool,
        principal: Reader,
        pending: Annotated[bool, Query(description="The one waiting to be activated, not the one in use.")] = False,
    ):
        administrator(principal)
        row = await microsoft_row(pool)
        pem = row["next_certificate_pem" if pending else "certificate_pem"]
        if pem is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="there is no such certificate")
        return Response(
            pem,
            media_type="application/x-pem-file",
            headers={"Content-Disposition": 'attachment; filename="cerebro-calendar.crt"', "Cache-Control": "no-store"},
        )

    @app.post(
        "/integrations/microsoft/certificate/activate",
        response_model=IntegrationOut,
        tags=["Integrations"],
        summary="Start using the pending certificate",
        description="Administrators only. After uploading it to Entra. The previous private key is discarded.",
    )
    async def activate_certificate(pool: Pool, principal: Writer):
        administrator(principal)
        row = await microsoft_row(pool)
        if row["next_certificate_pem"] is None:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="there is no pending certificate")
        await pool.execute(
            "UPDATE integrations SET private_key_enc = next_private_key_enc, certificate_pem = next_certificate_pem, "
            "certificate_expires_on = next_certificate_expires_on, next_private_key_enc = NULL, "
            "next_certificate_pem = NULL, next_certificate_expires_on = NULL, updated_at = now() "
            "WHERE provider = 'microsoft'"
        )
        return await integration_view(pool, "microsoft")

    # ---------------------------------------------------------------- everyone's accounts

    @app.get(
        "/providers",
        response_model=ProviderList,
        tags=["Connections"],
        summary="List what can be connected",
        description="Which providers this server offers, and how each one is connected.",
    )
    async def list_providers(pool: Pool, principal: Reader):
        items = []
        for provider in integrations.PROVIDERS:
            found = await integration_view(pool, provider)
            items.append(
                {
                    "provider": provider,
                    "name": found["name"],
                    "available": found["configured"] and found["state"] not in ("expired", "unavailable"),
                    "connect": "password" if provider == "caldav" else "oauth",
                    "redirect_mode": found["redirect_mode"],
                }
            )
        return {"items": items}

    async def find_connection(pool: asyncpg.Pool, principal: Principal, connection_id: UUID) -> asyncpg.Record:
        row = await pool.fetchrow(
            f"{CONNECTION_SELECT} WHERE k.id = $1 AND k.user_id = $2", connection_id, owner(principal)
        )
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="connection not found")
        return row

    @app.get(
        "/connections",
        response_model=ConnectionList,
        tags=["Connections"],
        summary="List your connected accounts",
        description="The caller's own accounts. `status` is `reauth` when the account has to be connected again.",
    )
    async def list_connections(pool: Pool, principal: Reader):
        rows = await pool.fetch(
            f"{CONNECTION_SELECT} WHERE k.user_id = $1 ORDER BY k.provider, k.account, k.id", owner(principal)
        )
        return {"items": [dict(row) for row in rows], "total": len(rows)}

    async def save_connection(
        pool: asyncpg.Pool, user_id: UUID, provider: str, account: str, host: str | None, held: dict[str, Any]
    ) -> dict[str, Any]:
        """Creates the connection, or renews the credential of the same account."""
        encrypted = encrypt(settings, json.dumps(held))
        async with pool.acquire() as conn, conn.transaction():
            count = await conn.fetchval(
                "SELECT count(*) FROM connections WHERE user_id = $1 AND NOT (provider = $2 AND account = $3)",
                user_id, provider, account,
            )  # fmt: skip
            if count >= MAX_CONNECTIONS:
                raise HTTPException(status.HTTP_409_CONFLICT, detail=f"you already have {MAX_CONNECTIONS} accounts")
            connection_id = await conn.fetchval(
                "INSERT INTO connections (user_id, provider, account, server_host, credentials_enc) "
                "VALUES ($1, $2, $3, $4, $5) ON CONFLICT (user_id, provider, account, coalesce(server_host, '')) "
                "DO UPDATE SET credentials_enc = $5, status = 'ok', error = NULL, updated_at = now() RETURNING id",
                user_id, provider, account, host, encrypted,
            )  # fmt: skip
            await conn.execute(
                "UPDATE calendars SET next_sync_at = now(), sync_error = NULL WHERE connection_id = $1", connection_id
            )
        return dict(await pool.fetchrow(f"{CONNECTION_SELECT} WHERE k.id = $1", connection_id))

    @app.post(
        "/connections/oauth/start",
        response_model=StartOut,
        tags=["Connections"],
        summary="Start connecting a Google or Microsoft account",
        description=(
            "Gives the address to open at the provider. The `state` works once, for ten minutes, and only for the "
            "user who asked. With `mode` `paste` the browser lands on an http://localhost address that does not "
            "load: the person copies it into `POST /connections/oauth/complete`."
        ),
    )
    async def start_connection(body: StartIn, pool: Pool, principal: Writer):
        user_id = owner(principal)
        app_settings = await oauth.load_app(pool, settings, body.provider)
        if app_settings is None:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="an administrator has to set up this integration first")
        address, mode = integrations.redirect(settings)
        state = secrets.token_urlsafe(32)
        verifier, challenge = oauth.pkce()
        expires = datetime.now(UTC) + timedelta(minutes=STATE_MINUTES)
        await pool.execute("DELETE FROM oauth_states WHERE expires_at < now() OR (user_id = $1 AND provider = $2)", user_id, body.provider)
        await pool.execute(
            "INSERT INTO oauth_states (state_hash, user_id, provider, verifier_enc, redirect_uri, expires_at) "
            "VALUES ($1, $2, $3, $4, $5, $6)",
            state_hash(state), user_id, body.provider, encrypt(settings, verifier), address, expires,
        )  # fmt: skip
        return {
            "authorization_url": app_settings.authorize_url(address, state, challenge),
            "state": state,
            "redirect_uri": address,
            "mode": mode,
            "expires_at": expires,
        }

    @app.get(
        "/oauth/callback",
        tags=["Connections"],
        summary="Return address of a provider sign-in",
        description=(
            "Where the provider sends the browser. It attaches nothing: it only hands `code` and `state` to the "
            "portal, in the fragment of `/calendar/connect`. Needs no token."
        ),
        response_class=RedirectResponse,
        status_code=302,
    )
    async def oauth_callback(
        code: Annotated[str | None, Query(max_length=4000, description="Authorization code.")] = None,
        state: Annotated[str | None, Query(max_length=200, description="The state of the sign-in.")] = None,
        error: Annotated[str | None, Query(max_length=200, description="Why the provider refused.")] = None,
    ):
        public = settings.cerebro_public_url.rstrip("/")
        if not public:
            return PlainTextResponse("Copy the address of this page and paste it into cerebro.")
        given = {k: v for k, v in (("code", code), ("state", state), ("error", error)) if v}
        return RedirectResponse(
            f"{public}/calendar/connect#{urlencode(given)}",
            status_code=302,
            headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"},
        )

    @app.post(
        "/connections/oauth/complete",
        response_model=ConnectionOut,
        tags=["Connections"],
        summary="Finish connecting an account",
        description=(
            "Give `code` and `state`, or paste the whole landing address as `callback_url`. The signed-in user must "
            "be the one who started."
        ),
    )
    async def complete_connection(body: CompleteIn, pool: Pool, syncer: Sync, principal: Writer):
        user_id = owner(principal)
        code, state = body.code, body.state
        error = None
        if body.callback_url:
            try:
                parts = urlsplit(body.callback_url)
            except ValueError:
                raise unusable("that is not an address") from None
            given = {**parse_qs(parts.fragment), **parse_qs(parts.query)}
            code, state, error = (given.get(k, [None])[0] for k in ("code", "state", "error"))
        if not state or not (code or error):
            raise unusable("give the address the browser landed on, or its code and state")
        # Single use, and only for who started it: anyone else gets the same answer as for no state at all.
        row = await pool.fetchrow(
            "DELETE FROM oauth_states WHERE state_hash = $1 AND user_id = $2 AND expires_at > now() RETURNING *",
            state_hash(state),
            user_id,
        )
        if row is None:
            raise unusable("this sign-in is not yours, was used already or expired: start again")
        if error or not code:
            raise unusable("the provider did not grant access")
        provider = row["provider"]
        app_settings = await oauth.load_app(pool, settings, provider)
        if app_settings is None:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="the integration was removed")
        try:
            data = await oauth.token_request(
                app_settings,
                {
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": row["redirect_uri"],
                    "code_verifier": secretbox.decrypt(settings.calendar_secret_key, row["verifier_enc"]),
                },
                syncer.transport,
            )
        except AuthError:
            raise unusable("the code was refused: it may have expired, start again") from None
        if not data.get("refresh_token"):
            raise unusable("the provider gave no lasting access: start again and accept everything it asks")
        if provider == "google":
            if not set(oauth.GOOGLE_SCOPES) <= set(str(data.get("scope", "")).split()):
                raise unusable("calendar access was not granted: start again and tick every permission")
            url = "https://www.googleapis.com/calendar/v3/users/me/calendarList/primary"
            account = str((await bearer_json(url, data["access_token"], syncer.transport)).get("id") or "")
        else:
            claims = oauth.id_claims(data)
            account = str(claims.get("preferred_username") or claims.get("email") or "")
            if not account:
                found = await bearer_json(GRAPH_ME_CALENDAR, data["access_token"], syncer.transport)
                account = str((found.get("owner") or {}).get("address") or "")
        if not account:
            raise unusable("the account could not be identified")
        return await save_connection(pool, user_id, provider, account[:300], None, oauth.credentials(data))

    @app.post(
        "/connections/caldav",
        response_model=ConnectionOut,
        tags=["Connections"],
        summary="Connect a CalDAV account",
        description=(
            "Server address, user name and app password, checked before they are stored. The same account again "
            "renews its password. Only public https addresses unless the operator allows private ones."
        ),
    )
    async def connect_caldav(body: CalDavIn, pool: Pool, syncer: Sync, principal: Writer):
        user_id = owner(principal)
        url = body.server_url
        if "://" not in url:
            url = f"https://{url}"
        try:
            url = normalize_url(url)
        except FetchError as exc:
            raise unusable(str(exc)) from exc
        parts = urlsplit(url)
        if parts.scheme.lower() != "https" and not settings.calendar_allow_private_urls:
            raise unusable("the address must be https: the password would travel unprotected")
        client = CalDav(syncer.dav, url, body.username, body.password)
        try:
            home = await client.home()
            client.url = home
            await client.calendars()
        except ProviderError as exc:
            # 422, not the status of a provider failure: what was typed has to be fixed.
            raise unusable(str(exc)) from None
        held = {"url": home, "username": body.username, "password": body.password}
        return await save_connection(pool, user_id, "caldav", body.username, parts.netloc[:255], held)

    @app.get(
        "/connections/{connection_id}/calendars",
        response_model=RemoteCalendarList,
        tags=["Connections"],
        summary="List the calendars of an account",
        description="Asks the provider. `calendar_id` names the ones synchronized already.",
    )
    async def list_remote_calendars(connection_id: ConnectionId, pool: Pool, syncer: Sync, principal: Reader):
        connection = await find_connection(pool, principal, connection_id)
        found = await remote_calendars(pool, syncer, connection)
        added = {
            r["remote_id"]: r
            for r in await pool.fetch("SELECT id, remote_id FROM calendars WHERE connection_id = $1", connection_id)
        }
        return {
            "items": [
                {
                    "remote_id": c.remote_id,
                    "name": c.name,
                    "color": c.color,
                    "writable": c.writable,
                    "calendar_id": added[c.remote_id]["id"] if c.remote_id in added else None,
                }
                for c in found
            ]
        }

    async def remote_calendars(pool: asyncpg.Pool, syncer: Syncer, connection: asyncpg.Record):
        client = providers.client(pool, settings, connection, transport=syncer.transport, dav=syncer.dav)
        try:
            found = await client.calendars()
        except AuthError as exc:
            await pool.execute(
                "UPDATE connections SET status = 'reauth', error = $2 WHERE id = $1", connection["id"], str(exc)
            )
            raise
        # What the account may write can change at the provider.
        for calendar in found:
            await pool.execute(
                "UPDATE calendars SET remote_writable = $3 WHERE connection_id = $1 AND remote_id = $2",
                connection["id"], calendar.remote_id, calendar.writable,
            )  # fmt: skip
        return found

    @app.post(
        "/connections/{connection_id}/sync",
        response_model=ConnectionOut,
        tags=["Connections"],
        summary="Synchronize an account now",
        description="Every calendar synchronized from it. Each one says its outcome in `sync_error`.",
    )
    async def sync_connection(connection_id: ConnectionId, pool: Pool, syncer: Sync, principal: Writer):
        await find_connection(pool, principal, connection_id)
        due = await pool.fetch(
            "SELECT id FROM calendars WHERE connection_id = $1 AND (last_attempt_at IS NULL OR last_attempt_at < "
            "now() - make_interval(secs => $2))",
            connection_id,
            float(settings.calendar_manual_sync_seconds),
        )
        for row in due:
            try:
                await syncer.sync(row["id"])
            except Busy:
                pass
        return dict(await find_connection(pool, principal, connection_id))

    @app.delete(
        "/connections/{connection_id}",
        response_model=RemovedOut,
        tags=["Connections"],
        summary="Disconnect an account",
        description=(
            "Removes the account and the local copy of its calendars, with the changes not sent yet. Nothing is "
            "deleted at the provider."
        ),
    )
    async def delete_connection(connection_id: ConnectionId, pool: Pool, syncer: Sync, principal: Writer):
        row = await find_connection(pool, principal, connection_id)
        token = None
        if row["provider"] == "google":
            shared = await pool.fetchval(
                "SELECT count(*) FROM connections WHERE provider = 'google' AND account = $1 AND id <> $2",
                row["account"], connection_id,
            )  # fmt: skip
            if not shared:
                try:
                    held = json.loads(secretbox.decrypt(settings.calendar_secret_key, row["credentials_enc"]))
                    token = held.get("refresh_token")
                except (secretbox.SecretError, ValueError):
                    token = None
        await pool.execute("DELETE FROM connections WHERE id = $1", connection_id)
        if token:
            await oauth.revoke_google(token, syncer.transport)
        return {"id": str(connection_id), "status": "disconnected"}


async def bearer_json(url: str, token: str, transport: httpx.AsyncBaseTransport | None) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(transport=transport, timeout=oauth.TIMEOUT, trust_env=False) as client:
            response = await client.get(url, headers={"Authorization": f"Bearer {token}"})
        if response.status_code != 200:
            raise ProviderError(f"the provider answered {response.status_code}; is the calendar API enabled?")
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise ProviderError("the provider could not be reached") from None
