"""The `.zip` a category is exported to and imported from (documents as Markdown).

    category.json       manifest: format, version, kind, category and the list of items
    documents/<name>.md   one file per item, readable without cerebro

Pure (no I/O beyond the bytes it is given). An imported file is hostile until proven otherwise:
its size, its number of entries and what each one expands to are limited, only the entries the
manifest names are read, and nothing is ever written to disk. cerebro-flows has its own copy
of this module (services share no code).
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

FORMAT = "cerebro-category"
VERSION = 1
KIND = "documents"
FOLDER = "documents"
EXTENSION = ".md"
MANIFEST = "category.json"

# An export over these is refused, so that what is exported can always be imported.
MAX_ZIP_BYTES = 15 * 1024 * 1024  # under the gateway's body limit
MAX_ITEMS = 2000
MAX_TOTAL_BYTES = 50 * 1024 * 1024  # uncompressed
MAX_ENTRY_BYTES = 4 * 1024 * 1024
MAX_MANIFEST_BYTES = 4 * 1024 * 1024

# bzip2 and lzma can expand far beyond what one read asks for.
_COMPRESSION = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
_SAFE_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,120}[A-Za-z0-9_-])?")


class TransferError(ValueError):
    """The file as a whole cannot be used."""


class TooLargeError(TransferError):
    pass


@dataclass(frozen=True)
class Item:
    identifier: str
    title: str
    text: str | None  # None when `error` says why it could not be read
    error: str | None = None


@dataclass(frozen=True)
class Package:
    category: dict[str, Any]
    items: list[Item]


def storable(value: str) -> bool:
    """Whether Postgres can store the text: no NUL and no unpaired surrogate."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return "\x00" not in value


def too_large(what: str) -> TooLargeError:
    return TooLargeError(f"{what}, over what one export or import can hold")


def build_zip(category: dict[str, Any], items: list[tuple[str, str, str]]) -> bytes:
    """`items` are `(identifier, title, text)`."""
    if len(items) > MAX_ITEMS:
        raise too_large(f"{len(items)} items (limit {MAX_ITEMS})")
    entries: list[dict[str, str]] = []
    taken: set[str] = set()
    total = 0
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for number, (identifier, title, text) in enumerate(items, 1):
            # Identifiers are free text: only a plain one names its file. Compared without case,
            # for the filesystems that ignore it.
            stem = identifier if _SAFE_NAME.fullmatch(identifier) else f"item-{number}"
            name, n = stem, 1
            while name.lower() in taken:
                n += 1
                name = f"{stem}-{n}"
            taken.add(name.lower())
            path = f"{FOLDER}/{name}{EXTENSION}"
            data = text.encode("utf-8")
            total += len(data)
            if total > MAX_TOTAL_BYTES:
                raise too_large(f"more than {MAX_TOTAL_BYTES // (1024 * 1024)} MB of content")
            zf.writestr(path, data)
            entries.append({"identifier": identifier, "title": title, "file": path})
        manifest = {
            "format": FORMAT,
            "version": VERSION,
            "kind": KIND,
            "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "category": category,
            "items": entries,
        }
        zf.writestr(MANIFEST, json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    if out.tell() > MAX_ZIP_BYTES:
        raise too_large(f"a file of more than {MAX_ZIP_BYTES // (1024 * 1024)} MB")
    return out.getvalue()


def _read_entry(zf: zipfile.ZipFile, name: str, limit: int) -> bytes:
    """The entry `name`, never more than `limit + 1` bytes of it."""
    info = zf.getinfo(name)
    if info.flag_bits & 0x1:
        raise TransferError("it is encrypted")
    if info.compress_type not in _COMPRESSION:
        raise TransferError("it uses an unsupported compression")
    if info.file_size > limit:
        raise TooLargeError(f"it is larger than {limit} bytes")
    with zf.open(info) as handle:
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise TooLargeError(f"it is larger than {limit} bytes")
    return data


def read_zip(data: bytes) -> Package:
    """Raises `TransferError` when the file cannot be used at all; a problem of one item is
    reported in it."""
    try:
        return _read_zip(data)
    except TransferError:
        raise
    except Exception as exc:  # zipfile and zlib raise many kinds of error on damaged input
        raise TransferError("the file is not a readable .zip") from exc


def _read_zip(data: bytes) -> Package:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        if len(zf.infolist()) > 2 * MAX_ITEMS + 10:
            raise TooLargeError(f"the .zip has too many entries (limit {MAX_ITEMS} items)")
        names = set(zf.namelist())
        if MANIFEST not in names:
            raise TransferError(f"the .zip has no {MANIFEST} at its root: it is not a cerebro category export")
        try:
            manifest = json.loads(_read_entry(zf, MANIFEST, MAX_MANIFEST_BYTES).decode("utf-8-sig"))
        except (ValueError, RecursionError) as exc:
            if isinstance(exc, TransferError):
                raise TransferError(f"{MANIFEST}: {exc}") from exc
            raise TransferError(f"{MANIFEST} is not valid JSON") from exc
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
            raise TransferError(f"{MANIFEST} is not that of a cerebro category export")
        if manifest.get("version") != VERSION:
            raise TransferError(f"unsupported export version (this server reads version {VERSION})")
        if manifest.get("kind") != KIND:
            raise TransferError(f"this is not an export of {KIND}")
        category, entries = manifest.get("category"), manifest.get("items")
        if not isinstance(category, dict) or not isinstance(entries, list):
            raise TransferError(f"{MANIFEST} needs a 'category' and a list of 'items'")
        if len(entries) > MAX_ITEMS:
            raise TooLargeError(f"{len(entries)} items, over the limit of {MAX_ITEMS}")
        for value in category.values():
            if isinstance(value, str) and not storable(value):
                raise TransferError(f"{MANIFEST}: the category has characters that cannot be stored")

        items: list[Item] = []
        read: set[str] = set()
        identifiers: set[str] = set()
        total = 0
        for number, entry in enumerate(entries, 1):
            if not isinstance(entry, dict):
                raise TransferError(f"{MANIFEST}: item {number} is not an object")
            identifier, title, path = (entry.get(key) for key in ("identifier", "title", "file"))
            if not (isinstance(identifier, str) and identifier and storable(identifier)):
                items.append(Item(f"item {number}", "", None, "it has no usable identifier"))
                continue
            title = title if isinstance(title, str) and storable(title) else ""
            error, text = None, None
            if identifier in identifiers:
                error = "the file lists this identifier twice"
            elif not isinstance(path, str) or path not in names:
                error = "its file is not in the .zip"
            else:
                # One file per item: many items sharing one would multiply what is written.
                if path in read:
                    raise TransferError(f"{MANIFEST}: two items name the same file")
                read.add(path)
                try:
                    raw = _read_entry(zf, path, MAX_ENTRY_BYTES)
                    total += len(raw)
                    if total > MAX_TOTAL_BYTES:
                        raise _TotalExceeded
                    text = raw.decode("utf-8")
                    if not storable(text):
                        error, text = "its file has characters that cannot be stored", None
                except _TotalExceeded:
                    raise TooLargeError(
                        f"the .zip holds more than {MAX_TOTAL_BYTES // (1024 * 1024)} MB of content"
                    ) from None
                except UnicodeDecodeError:
                    error = "its file is not UTF-8 text"
                except TransferError as exc:
                    error = f"its file cannot be read: {exc}"
            identifiers.add(identifier)
            items.append(Item(identifier, title, text, error))
        return Package(category, items)


class _TotalExceeded(Exception):
    pass


def download_name(slug: str) -> str:
    """The file name offered for the export of a category; safe inside a header."""
    return (re.sub(r"[^A-Za-z0-9._-]+", "-", slug).strip("-.") or "category")[:100] + ".zip"
