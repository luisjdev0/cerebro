"""OAuth 2.0 against Google and Microsoft (authorization code with PKCE), and the authenticated
requests to their APIs. Tokens and secrets stay encrypted in the database and are never logged."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import secrets
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import asyncpg
import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID

from cerebro_calendar import secretbox
from cerebro_calendar.config import Settings
from cerebro_calendar.remote.base import (
    AuthError,
    ConflictError,
    GoneError,
    ProviderError,
)

GOOGLE_AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE = "https://oauth2.googleapis.com/revoke"
GOOGLE_SCOPES = (
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
)
MICROSOFT_LOGIN = "https://login.microsoftonline.com"
MICROSOFT_SCOPES = "openid email profile offline_access https://graph.microsoft.com/Calendars.ReadWrite"
ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
CERTIFICATE_DAYS = 730
TIMEOUT = 30.0


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def pkce() -> tuple[str, str]:
    """`(verifier, S256 challenge)`."""
    verifier = secrets.token_urlsafe(48)
    return verifier, _b64(hashlib.sha256(verifier.encode("ascii")).digest())


def new_certificate() -> tuple[str, str, datetime]:
    """A key pair and its self-signed certificate: `(private key PEM, certificate PEM, expiry)`."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "cerebro calendar")])
    now = datetime.now(UTC).replace(microsecond=0)
    expires = now + timedelta(days=CERTIFICATE_DAYS)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(expires)
        .sign(key, hashes.SHA256())
    )
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode("ascii")
    return private, certificate.public_bytes(serialization.Encoding.PEM).decode("ascii"), expires


def thumbprint(certificate_pem: str) -> str:
    """SHA-1 fingerprint in hex, as the Entra admin center shows it."""
    certificate = x509.load_pem_x509_certificate(certificate_pem.encode("ascii"))
    return certificate.fingerprint(hashes.SHA1()).hex().upper()  # noqa: S303 - an identifier, not a signature


def client_assertion(client_id: str, audience: str, private_pem: str, certificate_pem: str) -> str:
    """The JWT that stands for a client secret (PS256, `x5t#S256`)."""
    certificate = x509.load_pem_x509_certificate(certificate_pem.encode("ascii"))
    key = serialization.load_pem_private_key(private_pem.encode("ascii"), password=None)
    now = int(time.time())
    header = {"alg": "PS256", "typ": "JWT", "x5t#S256": _b64(certificate.fingerprint(hashes.SHA256()))}
    claims = {
        "aud": audience, "iss": client_id, "sub": client_id, "jti": str(uuid.uuid4()),
        "iat": now, "nbf": now - 60, "exp": now + 300,
    }  # fmt: skip
    signed = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(claims).encode())}"
    signature = key.sign(
        signed.encode("ascii"), padding.PSS(padding.MGF1(hashes.SHA256()), hashes.SHA256().digest_size), hashes.SHA256()
    )
    return f"{signed}.{_b64(signature)}"


@dataclass(frozen=True)
class App:
    """What the administrator set up for one provider."""

    provider: str
    client_id: str
    tenant: str
    credential_type: str
    secret: str | None = None
    private_key: str | None = None
    certificate: str | None = None

    @property
    def token_url(self) -> str:
        return GOOGLE_TOKEN if self.provider == "google" else f"{MICROSOFT_LOGIN}/{self.tenant}/oauth2/v2.0/token"

    def authorize_url(self, redirect_uri: str, state: str, challenge: str) -> str:
        params = {
            "client_id": self.client_id, "redirect_uri": redirect_uri, "response_type": "code", "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256",
        }  # fmt: skip
        if self.provider == "google":
            # offline + consent: without both Google gives no refresh token on a second connection.
            params.update(scope=" ".join(GOOGLE_SCOPES), access_type="offline", prompt="consent select_account")
            return f"{GOOGLE_AUTHORIZE}?{urlencode(params)}"
        params.update(scope=MICROSOFT_SCOPES, response_mode="query", prompt="select_account")
        return f"{MICROSOFT_LOGIN}/{self.tenant}/oauth2/v2.0/authorize?{urlencode(params)}"

    def client_fields(self) -> dict[str, str]:
        fields = {"client_id": self.client_id}
        if self.credential_type == "certificate":
            if not self.private_key or not self.certificate:
                raise ProviderError("the administrator has not generated the certificate")
            fields["client_assertion_type"] = ASSERTION_TYPE
            fields["client_assertion"] = client_assertion(
                self.client_id, self.token_url, self.private_key, self.certificate
            )
        else:
            if not self.secret:
                raise ProviderError("the administrator has not set the client secret")
            fields["client_secret"] = self.secret
        return fields


async def load_app(db: asyncpg.Pool, settings: Settings, provider: str) -> App | None:
    row = await db.fetchrow("SELECT * FROM integrations WHERE provider = $1", provider)
    if row is None:
        return None
    key = settings.calendar_secret_key
    return App(
        provider=provider,
        client_id=row["client_id"],
        tenant=row["tenant"] or "common",
        credential_type=row["credential_type"],
        secret=secretbox.decrypt(key, row["secret_enc"]) if row["secret_enc"] else None,
        private_key=secretbox.decrypt(key, row["private_key_enc"]) if row["private_key_enc"] else None,
        certificate=row["certificate_pem"],
    )


async def token_request(
    app: App, fields: dict[str, str], transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, Any]:
    """One call to the token endpoint. Only the error code of a refusal is repeated: the rest of the
    answer could hold what was sent."""
    try:
        async with httpx.AsyncClient(transport=transport, timeout=TIMEOUT, trust_env=False) as client:
            response = await client.post(app.token_url, data={**app.client_fields(), **fields})
        data = response.json()
    except (httpx.HTTPError, ValueError):
        raise ProviderError("the sign-in service of the provider could not be reached") from None
    if response.status_code == 200 and isinstance(data, dict) and data.get("access_token"):
        return data
    code = str(data.get("error", "")) if isinstance(data, dict) else ""
    code = code if code.replace("_", "").isalnum() and len(code) <= 60 else "unknown"
    if code in ("invalid_grant", "interaction_required", "consent_required"):
        raise AuthError("the provider no longer accepts the sign-in: connect the account again")
    if code in ("invalid_client", "unauthorized_client"):
        raise ProviderError("the provider refused the application's credential: an administrator has to check it")
    raise ProviderError(f"the provider refused the sign-in ({code})")


def credentials(data: dict[str, Any], refresh_token: str | None = None) -> dict[str, Any]:
    """What is stored (encrypted) of a token answer."""
    return {
        "access_token": data["access_token"],
        "refresh_token": data.get("refresh_token") or refresh_token,
        "expires_at": time.time() + int(data.get("expires_in") or 3600),
    }


def id_claims(data: dict[str, Any]) -> dict[str, Any]:
    """The claims of the ID token. It came straight from the token endpoint over TLS, and is used only
    to name the account."""
    try:
        part = data["id_token"].split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (KeyError, IndexError, ValueError, AttributeError):
        return {}


# One refresh at a time per connection: a provider may replace the refresh token on use.
_locks: defaultdict[uuid.UUID, asyncio.Lock] = defaultdict(asyncio.Lock)


class Api:
    """Requests with the access token of one connection, refreshed when needed."""

    def __init__(
        self,
        pool: asyncpg.Pool,
        settings: Settings,
        connection_id: uuid.UUID,
        provider: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.pool, self.settings, self.connection_id = pool, settings, connection_id
        self.provider, self.transport = provider, transport
        self._refused: str | None = None

    async def access_token(self) -> str:
        async with _locks[self.connection_id]:
            stored = await self.pool.fetchval(
                "SELECT credentials_enc FROM connections WHERE id = $1", self.connection_id
            )
            if stored is None:
                raise ProviderError("the account was disconnected")
            # Removing the integration stops its accounts at once, not when the token runs out.
            app = await load_app(self.pool, self.settings, self.provider)
            if app is None:
                raise ProviderError("the administrator removed the integration")
            held = json.loads(secretbox.decrypt(self.settings.calendar_secret_key, stored))
            if held["expires_at"] > time.time() + 60 and held["access_token"] != self._refused:
                return held["access_token"]
            if not held.get("refresh_token"):
                raise AuthError("the sign-in expired: connect the account again")
            data = await token_request(
                app, {"grant_type": "refresh_token", "refresh_token": held["refresh_token"]}, self.transport
            )
            fresh = credentials(data, held["refresh_token"])
            await self.pool.execute(
                "UPDATE connections SET credentials_enc = $3, updated_at = now() WHERE id = $1 AND credentials_enc = $2",
                self.connection_id,
                stored,
                secretbox.encrypt(self.settings.calendar_secret_key, json.dumps(fresh)),
            )
            return fresh["access_token"]

    async def request(self, method: str, url: str, *, headers: dict[str, str] | None = None, **options) -> httpx.Response:
        for attempt in (1, 2):
            token = await self.access_token()
            try:
                async with httpx.AsyncClient(transport=self.transport, timeout=TIMEOUT, trust_env=False) as client:
                    response = await client.request(
                        method, url, headers={**(headers or {}), "Authorization": f"Bearer {token}"}, **options
                    )
            except httpx.HTTPError:
                raise ProviderError("the provider could not be reached") from None
            if response.status_code == 401 and attempt == 1:
                self._refused = token
                continue
            break
        status = response.status_code
        if status < 300:
            return response
        if status == 401:
            raise AuthError("the provider no longer accepts the sign-in: connect the account again")
        if status in (404, 410):
            raise GoneError("it is not at the provider any more")
        if status in (409, 412):
            raise ConflictError("it changed at the provider")
        if status == 429:
            raise ProviderError("the provider asks to slow down; it will be tried again")
        raise ProviderError(f"the provider answered {status}")

    async def json(self, method: str, url: str, **options) -> dict[str, Any]:
        response = await self.request(method, url, **options)
        try:
            return response.json()
        except ValueError:
            raise ProviderError("the provider answered something that cannot be read") from None


async def revoke_google(token: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Best effort: a failure leaves a grant the user can remove in their Google account."""
    try:
        async with httpx.AsyncClient(transport=transport, timeout=10, trust_env=False) as client:
            await client.post(GOOGLE_REVOKE, data={"token": token})
    except httpx.HTTPError:
        pass
