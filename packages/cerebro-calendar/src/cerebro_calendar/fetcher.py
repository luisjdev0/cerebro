"""Downloads an imported calendar, or talks to a CalDAV server, at an address a user typed, without letting it reach anything
the server can reach and the user cannot (SSRF).

- http and https only, no credentials in the address.
- The host is resolved here, every address it resolves to must be public, and the connection goes
  to the address that was checked (the certificate is still verified against the host name): a name
  that answers differently a moment later (DNS rebinding) changes nothing.
- Every redirect goes through the same checks.
- Size and total time are limited.

The address is a secret: no message raised here contains it, and `httpx`'s own request logging is
turned off.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
import zlib
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

# httpx logs every request with its address at INFO.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

MAX_REDIRECTS = 5
MAX_URL_CHARS = 2000
USER_AGENT = "cerebro-calendar/1.0"
NAT64 = ipaddress.ip_network("64:ff9b::/96")
GLOBAL_UNICAST_V6 = ipaddress.ip_network("2000::/3")


class FetchError(Exception):
    """Why a download failed, in words that are safe to store and show."""


@dataclass(frozen=True)
class Fetched:
    content: bytes | None  # None: the source says nothing changed
    etag: str | None
    last_modified: str | None


def normalize_url(url: str) -> str:
    """The address to store: `webcal://` becomes https. Raises FetchError for anything else that
    cannot be fetched. Nothing is resolved here."""
    url = url.strip()
    if url.lower().startswith(("webcal://", "webcals://")):
        url = "https://" + url.split("://", 1)[1]
    if len(url) > MAX_URL_CHARS or not url.isprintable() or " " in url:
        raise FetchError("the address is not valid")
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - raises on a bad port
    except ValueError as exc:
        raise FetchError("the address is not valid") from exc
    if parts.scheme.lower() not in ("http", "https"):
        raise FetchError("only http and https addresses can be imported")
    if not parts.hostname:
        raise FetchError("the address has no host")
    if parts.username is not None or parts.password is not None:
        raise FetchError("an address with a user name or password is not supported")
    return url


def is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        # Addresses that carry an IPv4 one are judged by it.
        embedded = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if ip in NAT64:
            embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if embedded is not None:
            return is_public(str(embedded))
        if ip not in GLOBAL_UNICAST_V6:
            return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def is_never_allowed(address: str) -> bool:
    """Refused even when the operator allows private addresses: link-local (cloud metadata
    services live there), multicast and unspecified."""
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_link_local or ip.is_multicast or ip.is_unspecified


async def resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos]


@dataclass(frozen=True)
class Answer:
    status: int
    headers: dict[str, str]
    content: bytes
    url: str  # after redirects


def _same_domain(first: str, other: str) -> bool:
    """Whether the password may follow a redirect from `first` to `other`: the same host, one under
    it, or both iCloud's (which answers from p01-caldav and the like). Never a mere sibling: under a
    suffix such as co.uk that is somebody else."""
    return first == other or other.endswith(f".{first}") or (first.endswith(".icloud.com") and other.endswith(".icloud.com"))


class Fetcher:
    def __init__(
        self,
        *,
        allow_private: bool = False,
        max_bytes: int = 5_000_000,
        timeout: float = 30.0,
        resolver=resolve,
        transport: httpx.AsyncBaseTransport | None = None,  # tests
    ) -> None:
        self.allow_private = allow_private
        self.max_bytes = max_bytes
        self.timeout = timeout
        self.resolver = resolver
        self.transport = transport

    async def fetch(self, url: str, *, etag: str | None = None, last_modified: str | None = None) -> Fetched:
        try:
            async with asyncio.timeout(self.timeout):
                return await self._follow(url, etag, last_modified)
        except FetchError:
            raise
        except TimeoutError as exc:
            raise FetchError("the server took too long to answer") from exc
        # Their messages can carry the address: only the kind of failure is reported.
        except httpx.TimeoutException:
            raise FetchError("the server took too long to answer") from None
        except httpx.ConnectError:
            raise FetchError("could not connect to the server (or its certificate is not valid)") from None
        except (httpx.HTTPError, httpx.InvalidURL, zlib.error, UnicodeError, ValueError, OSError):
            raise FetchError("the download failed") from None

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
        authorization: str | None = None,
        max_bytes: int | None = None,
    ) -> Answer:
        """Any method against an address a user typed (CalDAV), with the checks of `fetch` on every hop.

        The method and body survive a redirect. `authorization` only follows a redirect inside the
        same domain, and is sent without TLS only when private addresses are allowed."""
        try:
            async with asyncio.timeout(self.timeout):
                return await self._send(method, url, headers or {}, content, authorization, max_bytes or self.max_bytes)
        except FetchError:
            raise
        except TimeoutError as exc:
            raise FetchError("the server took too long to answer") from exc
        except httpx.TimeoutException:
            raise FetchError("the server took too long to answer") from None
        except httpx.ConnectError:
            raise FetchError("could not connect to the server (or its certificate is not valid)") from None
        except (httpx.HTTPError, httpx.InvalidURL, zlib.error, UnicodeError, ValueError, OSError):
            raise FetchError("the request failed") from None

    async def _send(self, method, url, headers, content, authorization, max_bytes) -> Answer:
        first = None
        for _ in range(MAX_REDIRECTS + 1):
            url = normalize_url(url)
            original = httpx.URL(url)
            host = original.raw_host.decode("ascii")
            port = original.port or (443 if original.scheme == "https" else 80)
            address = await self._address(host, port)
            first = first or (original.scheme, host)
            if first[0] == "https" and original.scheme != "https":
                raise FetchError("the server redirected to an address without TLS")
            sent = {
                "Host": original.netloc.decode("ascii"),
                "User-Agent": USER_AGENT,
                "Accept-Encoding": "gzip",
                **headers,
            }
            if authorization and _same_domain(first[1], host):
                if original.scheme != "https" and not self.allow_private:
                    raise FetchError("the address must be https: the password would travel unprotected")
                sent["Authorization"] = authorization
            async with httpx.AsyncClient(
                transport=self.transport, timeout=self.timeout, follow_redirects=False, trust_env=False
            ) as client:
                request = client.build_request(
                    method, original.copy_with(host=address), headers=sent, content=content,
                    extensions={"sni_hostname": host},
                )  # fmt: skip
                response = await client.send(request, stream=True)
                try:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("location")
                        if not location:
                            raise FetchError("the server redirected without saying where")
                        url = urljoin(url, location)
                        if response.status_code == 303:
                            method, content = "GET", None
                        continue
                    body = await self._read(response, max_bytes)
                    return Answer(response.status_code, dict(response.headers), body, url)
                finally:
                    await response.aclose()
        raise FetchError("too many redirects")

    async def _address(self, host: str, port: int) -> str:
        try:
            addresses = await self.resolver(host, port)
        except (OSError, UnicodeError):
            raise FetchError("the host name cannot be resolved") from None
        if not addresses:
            raise FetchError("the host name cannot be resolved")
        for address in addresses:
            if (not self.allow_private and not is_public(address)) or (self.allow_private and is_never_allowed(address)):
                raise FetchError("the address points to a private or reserved network, which is not allowed")
        return addresses[0]

    async def _follow(self, url: str, etag: str | None, last_modified: str | None) -> Fetched:
        for _ in range(MAX_REDIRECTS + 1):
            url = normalize_url(url)
            original = httpx.URL(url)
            host = original.raw_host.decode("ascii")
            port = original.port or (443 if original.scheme == "https" else 80)
            address = await self._address(host, port)
            headers = {
                "Host": original.netloc.decode("ascii"),
                "User-Agent": USER_AGENT,
                "Accept": "text/calendar, */*;q=0.5",
                "Accept-Encoding": "gzip",
            }
            if etag:
                headers["If-None-Match"] = etag
            if last_modified:
                headers["If-Modified-Since"] = last_modified
            # A client per hop: a pooled connection must not serve another host name.
            async with httpx.AsyncClient(
                transport=self.transport, timeout=self.timeout, follow_redirects=False, trust_env=False
            ) as client:
                request = client.build_request(
                    "GET", original.copy_with(host=address), headers=headers, extensions={"sni_hostname": host}
                )
                response = await client.send(request, stream=True)
                try:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("location")
                        if not location:
                            raise FetchError("the server redirected without saying where")
                        url = urljoin(url, location)
                        continue
                    if response.status_code == 304:
                        return Fetched(None, etag, last_modified)
                    if response.status_code != 200:
                        raise FetchError(f"the server answered {response.status_code}")
                    content = await self._read(response)
                    return Fetched(content, _header(response, "etag"), _header(response, "last-modified"))
                finally:
                    await response.aclose()
        raise FetchError("too many redirects")

    async def _read(self, response: httpx.Response, max_bytes: int | None = None) -> bytes:
        """The body, decompressed here so that a small answer cannot expand past the limit."""
        encoding = response.headers.get("content-encoding", "identity").strip().lower()
        if encoding not in ("identity", "", "gzip"):
            raise FetchError("the server used a compression that is not supported")
        unzip = zlib.decompressobj(16 + zlib.MAX_WBITS) if encoding == "gzip" else None
        max_bytes = max_bytes or self.max_bytes
        too_big = FetchError(f"the calendar is larger than {max_bytes} bytes")
        body = bytearray()
        received = 0
        async for chunk in response.aiter_raw():
            received += len(chunk)
            if unzip is not None:
                chunk = unzip.decompress(chunk, max_bytes + 1 - len(body))
                if unzip.unconsumed_tail:
                    raise too_big
            body += chunk
            if len(body) > max_bytes or received > max_bytes:
                raise too_big
        return bytes(body)


def _header(response: httpx.Response, name: str) -> str | None:
    value = response.headers.get(name)
    return value[:500] if value and value.isascii() and value.isprintable() else None
