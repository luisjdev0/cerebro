# Releases and versions

## Versions

The whole repository has one version, following [Semantic Versioning](https://semver.org/). `CHANGELOG.md` collects what changed under `Unreleased` until the next version. The version of the portal, in its `package.json`, must be the same, and a test checks it.

## How a release happens {#release}

```diagram
Pull request :: Tests green
↓ merged to main
CHANGELOG.md :: A new version heading
↓ GitHub Actions
Release :: Tag | Command line for Linux and Windows
```

## Installations

Publishing a release does not update any server: each installation is updated by whoever runs it. See [updates](/docs/server/updates). The install scripts download the command line from the releases of this repository; set `CEREBRO_REPO` to use those of your fork.
