#!/usr/bin/env python3
"""Pin every Python dependency of what cerebro ships, with hashes.

    python scripts/lock_python.py              # after changing the dependencies of a pyproject.toml
    python scripts/lock_python.py --upgrade    # move every pin to its newest version

Needs `uv` on the PATH (`pip install uv`). One lock for CI (`requirements-dev.lock`) resolves
everything together; the lock of each image and of the CLI binary takes its versions from it, so
what ships is what was tested. The `cerebro-*` packages are never in a lock: they are installed
from this repository with `--no-deps` (on PyPI those names are not this project's).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = "3.13"  # the version of the images, CI and the release

# lock file -> (packages installed with it, their extras, further requirements)
BUILD = ["setuptools>=68"]  # build backend, so that installing from the repository fetches nothing
SERVICES = ("auth", "calendar", "docs", "flows", "hooks", "memory", "planner")
DEV_LOCK = "requirements-dev.lock"
LOCKS: dict[str, tuple[list[str], list[str], list[str]]] = {
    DEV_LOCK: ([f"cerebro-{p}" for p in (*SERVICES, "clients", "cli", "mcp")], ["dev"], BUILD),
    **{f"packages/cerebro-{s}/requirements.lock": ([f"cerebro-{s}"], [], BUILD) for s in SERVICES},
    "packages/cerebro-mcp/requirements.lock": (["cerebro-mcp", "cerebro-clients"], [], BUILD),
    "packages/cerebro-cli/requirements.lock": (
        ["cerebro-cli", "cerebro-clients", "cerebro-memory"],
        [],
        [*BUILD, "pyinstaller>=6"],
    ),
}


def requirements(packages: list[str], extras: list[str], more: list[str]) -> list[str]:
    """The third-party requirements of these packages."""
    found = set(more)
    for package in packages:
        project = tomllib.loads((ROOT / "packages" / package / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        declared = list(project.get("dependencies", []))
        for extra in extras:
            declared += project.get("optional-dependencies", {}).get(extra, [])
        found.update(d for d in declared if not d.startswith("cerebro-"))
    return sorted(found)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upgrade", action="store_true", help="ignore the current pins")
    args = parser.parse_args()
    uv = shutil.which("uv")
    if uv is None:
        print("uv is not installed: pip install uv", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        for lock, spec in LOCKS.items():  # the dev lock comes first: it constrains the others
            source = Path(tmp) / "requirements.in"
            source.write_text("\n".join(requirements(*spec)) + "\n", encoding="utf-8")
            command = [
                uv, "pip", "compile", str(source), "--output-file", lock, "--quiet", "--universal",
                "--python-version", PYTHON, "--generate-hashes", "--no-annotate",
                "--custom-compile-command", "python scripts/lock_python.py",
            ]  # fmt: skip
            if lock != DEV_LOCK:
                command += ["--constraints", DEV_LOCK]
            if args.upgrade and lock == DEV_LOCK:
                command.append("--upgrade")
            subprocess.run(command, cwd=ROOT, check=True)
            print(lock)
    return 0


if __name__ == "__main__":
    sys.exit(main())
