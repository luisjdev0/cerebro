"""Keeps secrets out of the logs: a feed secret is part of the path, the sign-in return carries its
code in the query, and the server's access log writes both."""

from __future__ import annotations

import logging
import re

FEED_SECRET = re.compile(r"(/feed/)[A-Za-z0-9_%-]{16,}")


CALLBACK_QUERY = re.compile(r"(/oauth/callback\?)[^\s\"]+")


def redact(text: str) -> str:
    return CALLBACK_QUERY.sub(r"\1[redacted]", FEED_SECRET.sub(r"\1[redacted]", text))


class RedactFeed(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        return True


def install() -> None:
    for name in ("uvicorn.access", "uvicorn.error"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactFeed) for f in logger.filters):
            logger.addFilter(RedactFeed())
