# Releases and versions {#releases}

## Versions {#versions}

The repository has one version, following [Semantic Versioning](https://semver.org/). `CHANGELOG.md` collects changes under `Unreleased` until the next one. The `version` in the portal's `package.json` must match the newest heading, and `version.test.ts` checks it. The sign-in screen and this site show it.

## Pinned dependencies {#dependencies}

Each image and the binary install their Python dependencies from a `requirements.lock` with hashes, and CI from `requirements-dev.lock`, so what ships is what was tested. After changing the dependencies of a `pyproject.toml`, run `python scripts/lock_python.py` (it needs `uv`); `--upgrade` moves every pin. A test fails when a lock misses a declared dependency. The portal is pinned by `pnpm-lock.yaml`.

## How a release happens {#release}

```mermaid
flowchart TD
    pr["Pull request with green tests"] --> main["Merge to main"]
    main --> new{"New version heading in CHANGELOG.md?"}
    new -->|"no"| stop["Nothing is published"]
    new -->|"yes"| wf["release-cli.yml"]
    wf --> bin["PyInstaller binaries for Linux and Windows"]
    bin --> gh["GitHub release and tag"]
```

The workflow can also be started by a `v*` tag or by hand. It installs `cerebro-clients`, `cerebro-memory` and `cerebro-cli` and builds one file per system, and publishes them with a `SHA256SUMS` file that the install scripts check. Its actions are pinned to a commit, only the publishing job can write, and what goes into the binary is pinned by hash. Work for the next major version accumulates on its release branch before reaching main.

## Installations {#installations}

A release publishes the command line; it does not update any server. Each installation is updated by whoever runs it, and migrations apply when the services start: see [updates](/docs/server/updates). The install scripts of `gateway/install` download from this repository; set `CEREBRO_REPO` to use a fork.
