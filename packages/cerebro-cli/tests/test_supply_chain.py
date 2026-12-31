"""How the repository is built, published and installed: pinned dependencies and actions, checked
downloads, commands that cannot fetch someone else's package, and the gateway's proxy trust."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
PACKAGES = {p.parent.name: tomllib.loads(p.read_text(encoding="utf-8"))["project"] for p in ROOT.glob("packages/*/pyproject.toml")}


def _name(requirement: str) -> str:
    return re.match(r"[A-Za-z0-9._-]+", requirement).group().lower().replace("_", "-")


def _declared(package: str, extras: tuple[str, ...] = ()) -> list[str]:
    project = PACKAGES[package]
    found = list(project.get("dependencies", []))
    for extra in extras:
        found += project.get("optional-dependencies", {}).get(extra, [])
    return found


# ------------------------------------------------------------------- pinned dependencies

LOCKS = {
    "requirements-dev.lock": (tuple(PACKAGES), ("dev",)),
    **{f"packages/cerebro-{s}/requirements.lock": ((f"cerebro-{s}",), ()) for s in ("auth", "calendar", "docs", "flows", "hooks", "memory", "planner")},
    "packages/cerebro-mcp/requirements.lock": (("cerebro-mcp", "cerebro-clients"), ()),
    "packages/cerebro-cli/requirements.lock": (("cerebro-cli", "cerebro-clients", "cerebro-memory"), ()),
}


def _pins(lock: str) -> dict[str, set[str]]:
    """name -> pinned versions; fails on anything that is not `name==version` with a hash."""
    text = (ROOT / lock).read_text(encoding="utf-8").replace("\\\n", " ")
    pins: dict[str, set[str]] = {}
    for line in filter(None, (raw.strip() for raw in text.splitlines())):
        if line.startswith("#"):
            continue
        match = re.match(r"([A-Za-z0-9._-]+)(?:\[[^\]]*\])?==([^ ;]+)", line)
        assert match and "--hash=sha256:" in line, f"{lock}: not pinned with a hash: {line[:80]}"
        pins.setdefault(_name(match[1]), set()).add(match[2])
    return pins


@pytest.mark.parametrize("lock", LOCKS)
def test_lock_pins_every_declared_dependency(lock):
    packages, extras = LOCKS[lock]
    pins = _pins(lock)
    wanted = {_name(d) for p in packages for d in _declared(p, extras) if not d.startswith("cerebro-")}
    assert not wanted - set(pins), f"{lock} is stale: run python scripts/lock_python.py"
    # Those names on PyPI are not this project's.
    assert not [n for n in pins if n.startswith("cerebro-")]


@pytest.mark.parametrize("lock", [n for n in LOCKS if n != "requirements-dev.lock"])
def test_what_ships_is_what_ci_tests(lock):
    tested = _pins("requirements-dev.lock")
    assert not {n: v for n, v in _pins(lock).items() if n in tested and not v <= tested[n]}


@pytest.mark.parametrize("package", ["cerebro-auth", "cerebro-calendar", "cerebro-docs", "cerebro-flows", "cerebro-hooks", "cerebro-memory", "cerebro-mcp", "cerebro-planner"])
def test_images_install_only_locked_dependencies(package):
    text = (ROOT / "packages" / package / "Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
    installs = re.findall(r"pip install [^&\n]+", text)
    assert installs and all("--require-hashes -r" in i or "--no-deps" in i for i in installs), installs


# ------------------------------------------------------------------- workflows


@pytest.mark.parametrize("workflow", sorted(ROOT.glob(".github/workflows/*.yml")), ids=lambda p: p.name)
def test_workflow_actions_are_pinned_and_read_only_by_default(workflow):
    text = workflow.read_text(encoding="utf-8")
    for used in re.findall(r"uses:\s*(\S+)", text):
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", used), used
    assert re.search(r"^permissions:\n  contents: read$", text, re.M)


def test_the_release_publishes_checksums():
    text = (ROOT / ".github/workflows/release-cli.yml").read_text(encoding="utf-8")
    assert "> SHA256SUMS" in text and "dist/SHA256SUMS" in text
    assert text.count("contents: write") == 1


# ------------------------------------------------------------------- install scripts

BINARY = b"#!/bin/sh\necho cerebro\n"
FAKE_CURL = """#!/bin/sh
# curl -fsSL <url> -o <file>: serves the files of $RELEASE_DIR
file="$RELEASE_DIR/$(basename "$2")"
[ -f "$file" ] || exit 22
cp "$file" "$4"
"""


@pytest.mark.skipif(sys.platform != "linux" or not shutil.which("sha256sum"), reason="install.sh is for Linux")
@pytest.mark.parametrize(
    ("sums", "skip", "installed"),
    [
        ("good", "", True),
        ("bad", "", False),
        ("other-file", "", False),
        (None, "", False),
        (None, "1", True),
    ],
)
def test_install_sh_installs_only_what_matches_the_checksum(tmp_path, sums, skip, installed):
    release, tools, target = tmp_path / "release", tmp_path / "tools", tmp_path / "bin"
    release.mkdir()
    tools.mkdir()
    (release / "cerebro-linux-amd64").write_bytes(BINARY)
    if sums:
        digest = hashlib.sha256(BINARY if sums != "bad" else b"tampered").hexdigest()
        name = "cerebro-linux-amd64" if sums != "other-file" else "cerebro-windows-amd64.exe"
        (release / "SHA256SUMS").write_text(f"{digest}  {name}\n")
    (tools / "curl").write_text(FAKE_CURL)
    (tools / "curl").chmod(0o755)
    env = {
        "PATH": f"{tools}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "RELEASE_DIR": str(release),
        "CEREBRO_INSTALL_DIR": str(target),
        "CEREBRO_SKIP_CHECKSUM": skip,
    }
    result = subprocess.run(["sh", str(ROOT / "gateway/install/install.sh")], env=env, capture_output=True, text=True)
    assert (result.returncode == 0) is installed, result.stderr
    assert (target / "cerebro").exists() is installed
    if installed:
        assert (target / "cerebro").read_bytes() == BINARY and os.access(target / "cerebro", os.X_OK)


# ------------------------------------------------------------------- documented commands

_LOCAL = {p: {_name(d) for d in _declared(p, ("dev",)) if d.startswith("cerebro-")} for p in PACKAGES}
_DOCUMENTS = [
    p
    for pattern in ("*.md", "docs/**/*.md", "packages/*/content/docs/**/*.md", ".github/workflows/*.yml", "requirements-dev.txt")
    for p in ROOT.glob(pattern)
    if p.name != "CHANGELOG.md"
]


def _install_commands(path: Path) -> list[str]:
    text = re.sub(r"[\\^]\n\s*", " ", path.read_text(encoding="utf-8"))
    if path.name == "requirements-dev.txt":
        return [" ".join(line for line in text.splitlines() if line.startswith("-e "))]
    return re.findall(r"pip install [^\n`]*", text)


@pytest.mark.parametrize("document", _DOCUMENTS, ids=lambda p: str(p.relative_to(ROOT)))
def test_install_commands_never_fetch_a_cerebro_package_from_pypi(document):
    for command in _install_commands(document):
        if "--no-deps" in command or "--require-hashes" in command:  # locks name no cerebro-* package
            continue
        # `pip install -e ".[dev]"` of one package alone resolves its cerebro-* dependencies on PyPI.
        assert not re.search(r"""(^|\s)["']?\.(\[\w+\])?["']?(\s|$)""", command), command
        given = set(re.findall(r"packages/(cerebro-[a-z]+)", command))
        missing = set().union(*(_LOCAL[p] if "[dev]" in command else {_name(d) for d in _declared(p) if d.startswith("cerebro-")} for p in given)) - given
        assert not missing, f"{command}: {sorted(missing)} would come from PyPI"


# ------------------------------------------------------------------- gateway


def test_the_gateway_passes_the_scheme_on_but_trusts_no_client_address_by_default():
    caddyfile = (ROOT / "gateway" / "Caddyfile").read_text()
    assert len(re.findall(r"^\{$", caddyfile, re.M)) == 1  # Caddy takes a single global block
    assert re.findall(r"trusted_proxies static (\S+)", caddyfile) == ["{$CEREBRO_TRUSTED_PROXIES:192.0.2.1/32}"]
    assert re.search(r"map \{header\.X-Forwarded-Proto\} \{forwarded_scheme\} \{\s+https https\s+default \{scheme\}", caddyfile)
    for service in ("cerebro-auth-api", "cerebro-mcp"):
        blocks = re.findall(rf"reverse_proxy {service}:8000 \{{(.*?)\}}", caddyfile, re.S)
        assert blocks and all("import keep_scheme" in block for block in blocks)
        assert len(blocks) == len(re.findall(rf"reverse_proxy {service}:8000", caddyfile))
