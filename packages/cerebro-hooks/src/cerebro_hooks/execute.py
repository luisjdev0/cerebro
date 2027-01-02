"""What a run does: call a webhook, or hand a command to the runner. Neither raises for a failure
of the target: the outcome, success or not, is the returned `Outcome`."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin

import httpx

from cerebro_hooks import secretbox
from cerebro_hooks.config import Settings, is_strong_secret

# httpx logs every request URL at INFO level, and a URL may carry a key in its query string.
logging.getLogger("httpx").setLevel(logging.WARNING)

MAX_OUTPUT_CHARS = 16_000
MAX_ERROR_CHARS = 2000
MAX_REDIRECTS = 5
REDIRECTS = (301, 302, 303, 307, 308)
# Never forwarded to another origin, besides the headers marked secret.
SENSITIVE_HEADERS = ("authorization", "cookie", "proxy-authorization")
RUNNER_GRACE_SECONDS = 30
NOT_CONFIGURED = (
    "the command runner is not configured: set HOOKS_RUNNER_SECRET, at least 32 random characters "
    "(and HOOKS_RUNNER_URL outside compose)"
)
NOT_RUNNING = (
    "the command runner is not running: start it with `docker compose --profile full --profile hooks-runner up -d`"
)


async def check_runner(settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> str | None:
    """Why a command cannot run now, or None when the runner answers and takes our secret."""
    if not runner_configured(settings):
        return NOT_CONFIGURED
    try:
        async with httpx.AsyncClient(transport=transport, trust_env=False, timeout=3) as client:
            response = await client.get(
                settings.hooks_runner_url.rstrip("/") + "/health",
                headers={"authorization": f"Bearer {settings.hooks_runner_secret}"},
            )
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
        return NOT_RUNNING
    if response.status_code == 401:
        return "the runner rejected the shared secret: HOOKS_RUNNER_SECRET differs between the API and the runner"
    return None if response.status_code == 200 else f"the runner answered HTTP {response.status_code}"


@dataclass
class Outcome:
    ok: bool
    attempts: int = 1
    http_status: int | None = None
    exit_code: int | None = None
    output: str | None = None
    error: str | None = None


def clip(text: str | None, limit: int) -> str | None:
    """Text as Postgres takes it (no NUL), cut to `limit`."""
    if text is None:
        return None
    text = text.replace("\x00", "")
    return text if len(text) <= limit else text[:limit] + "\n[... truncated]"


def redact(text: str, values: list[str]) -> str:
    """Hides the secret values, and the credential after `Bearer `/`Basic ` in them: a server may
    echo what it received."""
    found = set(values)
    found.update(value.split(" ", 1)[1].strip() for value in values if " " in value)
    for value in sorted(found, key=len, reverse=True):
        if len(value) >= 4:
            text = text.replace(value, "***")
    return text


def runner_configured(settings: Settings) -> bool:
    return bool(settings.hooks_runner_url) and is_strong_secret(settings.hooks_runner_secret)


def origin(url: httpx.URL) -> tuple[str, str, int | None]:
    return url.scheme, url.host, url.port


async def _request_once(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    headers: list[tuple[str, str, bool]],
    body: str | None,
    keep_bytes: int,
) -> tuple[int, str]:
    """One attempt, following redirects by hand: a redirect to another origin loses the secret and
    credential headers for the rest of the chain."""
    current = httpx.URL(url)
    content = None if body is None else body.encode("utf-8")
    for _ in range(MAX_REDIRECTS + 1):
        sent = {"accept-encoding": "identity", "user-agent": "cerebro-hooks"}
        sent.update({name.lower(): value for name, value, _secret in headers})
        async with client.stream(method, current, headers=sent, content=content) as response:
            location = response.headers.get("location")
            if response.status_code in REDIRECTS and location:
                target = httpx.URL(urljoin(str(current), location))
                if target.scheme not in ("http", "https"):
                    raise httpx.UnsupportedProtocol(f"redirected to a '{target.scheme}' URL")
                if origin(target) != origin(current):
                    headers = [h for h in headers if not h[2] and h[0].lower() not in SENSITIVE_HEADERS]
                    client.cookies.clear()
                if response.status_code == 303 or (response.status_code in (301, 302) and method == "POST"):
                    method = "GET" if method != "HEAD" else method
                    content = None
                    headers = [h for h in headers if h[0].lower() != "content-type"]
                current = target
                continue
            received = bytearray()
            async for chunk in response.aiter_raw():
                received += chunk
                if len(received) >= keep_bytes:
                    break
            return response.status_code, bytes(received[:keep_bytes]).decode("utf-8", errors="replace")
    raise httpx.TooManyRedirects(f"more than {MAX_REDIRECTS} redirects")


async def run_webhook(
    hook: dict[str, Any], settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
) -> Outcome:
    """Success is a 2xx answer. Connection errors, timeouts, 429 and 5xx are retried."""
    try:
        headers = [
            (h["name"], secretbox.decrypt(settings.hooks_secret_key, h["value"]) if h["secret"] else h["value"], h["secret"])
            for h in hook["headers"]
        ]
    except secretbox.SecretError as exc:
        return Outcome(False, attempts=0, error=str(exc))
    secret_values = [value for _, value, secret in headers if secret]
    # Enough that a secret cut at the end of what is kept still gets replaced whole.
    keep_bytes = MAX_OUTPUT_CHARS * 4 + max((len(v) for v in secret_values), default=0)

    outcome = Outcome(False)
    for attempt in range(1, hook["retries"] + 2):
        if attempt > 1:
            await asyncio.sleep(2 ** (attempt - 2))
        try:
            async with (
                asyncio.timeout(hook["timeout_seconds"]),
                httpx.AsyncClient(transport=transport, trust_env=False, timeout=hook["timeout_seconds"]) as client,
            ):
                code, text = await _request_once(client, hook["method"], hook["url"], headers, hook["body"], keep_bytes)
        except (TimeoutError, httpx.TimeoutException):
            outcome = Outcome(False, attempt, error=f"timed out after {hook['timeout_seconds']} s")
            continue
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
            message = redact(f"{type(exc).__name__}: {exc}", secret_values)
            outcome = Outcome(False, attempt, error=clip(message, MAX_ERROR_CHARS))
            continue
        ok = 200 <= code < 300
        outcome = Outcome(
            ok,
            attempt,
            http_status=code,
            output=clip(redact(text, secret_values), MAX_OUTPUT_CHARS),
            error=None if ok else f"HTTP {code}",
        )
        if ok or (code < 500 and code != 429):
            break
    return outcome


async def run_command(
    hook: dict[str, Any], script: str | None, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
) -> Outcome:
    """Sends the job to the runner and waits. Never retried: a command may not be repeatable."""
    if not runner_configured(settings):
        return Outcome(False, attempts=0, error=NOT_CONFIGURED)
    job: dict[str, Any] = {
        "hook_id": str(hook["id"]),
        "hook_name": hook["name"],
        "timeout": hook["timeout_seconds"],
        "max_output": MAX_OUTPUT_CHARS,
    }
    if script is None:
        job["command"] = hook["command"]
    else:
        job.update(script=script, args=list(hook["script_args"]))
    try:
        async with httpx.AsyncClient(
            transport=transport,
            trust_env=False,
            timeout=httpx.Timeout(hook["timeout_seconds"] + RUNNER_GRACE_SECONDS, connect=10),
        ) as client:
            response = await client.post(
                settings.hooks_runner_url.rstrip("/") + "/run",
                json=job,
                headers={"authorization": f"Bearer {settings.hooks_runner_secret}"},
            )
    except (httpx.ConnectError, httpx.ConnectTimeout):
        return Outcome(False, attempts=0, error=NOT_RUNNING)
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
        return Outcome(False, error=f"lost contact with the command runner ({type(exc).__name__})")

    if response.status_code != 200:
        reasons = {
            401: "the runner rejected the shared secret: HOOKS_RUNNER_SECRET differs between the API and the runner",
            409: "the runner is still running an earlier job of this hook",
            429: "the runner has too many jobs running",
        }
        return Outcome(False, error=reasons.get(response.status_code, f"the runner answered HTTP {response.status_code}"))
    try:
        result = response.json()
        code, timed_out, output = result["exit_code"], result["timed_out"], result["output"]
    except (ValueError, KeyError, TypeError):
        return Outcome(False, error="the runner sent an answer that cannot be read")
    if timed_out:
        error = f"timed out after {hook['timeout_seconds']} s; the process group was killed"
    else:
        error = None if code == 0 else f"exit code {code}"
    output = output.replace("\x00", "")
    return Outcome(error is None, exit_code=code, output=output[-(MAX_OUTPUT_CHARS + 100) :], error=error)
