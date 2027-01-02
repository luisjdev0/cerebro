"""Encryption of the secrets this module keeps (addresses of imported calendars, feed links), with a
key derived from `CALENDAR_SECRET_KEY`."""

import base64

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from cerebro_calendar.config import MIN_SECRET_LENGTH, is_strong_secret


class SecretError(RuntimeError):
    """The key is missing or weak, or it is not the one a value was encrypted with."""


def _fernet(secret_key: str) -> Fernet:
    if not is_strong_secret(secret_key):
        raise SecretError(
            f"CALENDAR_SECRET_KEY is not set, or is too weak (at least {MIN_SECRET_LENGTH} random characters: "
            "`openssl rand -hex 32`); imported calendars and feed links need it"
        )
    derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"cerebro-calendar secrets")
    return Fernet(base64.urlsafe_b64encode(derived.derive(secret_key.encode("utf-8"))))


def encrypt(secret_key: str, value: str) -> str:
    return _fernet(secret_key).encrypt(value.encode("utf-8")).decode("ascii")


def decrypt(secret_key: str, token: str) -> str:
    try:
        return _fernet(secret_key).decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise SecretError("a stored secret cannot be decrypted: CALENDAR_SECRET_KEY is not the one it was saved with") from exc
