#!/bin/sh
# Installs the `cerebro` CLI binary for Linux (amd64) from GitHub Releases.
#
# Served by this deployment's gateway at /install/install.sh (static file, see
# gateway/Caddyfile) -- meant to be run as:
#
#   curl -fsSL https://<your-gateway>/install/install.sh | sh
#
# Only downloads and installs the binary -- it does NOT know this deployment's
# public URL or any credentials. After installing, run `cerebro login` yourself
# (interactive; or `cerebro login --user <name> --url <gateway URL>`, or with
# `--token <token>`) (see
# luisjdev-pendientes/ecosistema-cerebro for why: a static script has no
# reliable way to know the URL it was fetched through, and `cerebro login`
# already does exactly this, tested and working).
set -eu

CEREBRO_REPO="${CEREBRO_REPO:-luisjdev0/cerebro}"
INSTALL_DIR="${CEREBRO_INSTALL_DIR:-$HOME/.local/bin}"
ASSET_NAME="cerebro-linux-amd64"
RELEASE="https://github.com/${CEREBRO_REPO}/releases/latest/download"

# Downloaded aside: nothing is installed unless it matches the release's SHA256SUMS.
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

echo "Downloading ${RELEASE}/${ASSET_NAME}..."
curl -fsSL "$RELEASE/$ASSET_NAME" -o "$TMP/$ASSET_NAME"

if [ "${CEREBRO_SKIP_CHECKSUM:-}" != "1" ]; then
  if ! curl -fsSL "$RELEASE/SHA256SUMS" -o "$TMP/SHA256SUMS"; then
    echo "This release publishes no SHA256SUMS, so the binary cannot be checked." >&2
    echo "Releases before 4.0 have none: set CEREBRO_SKIP_CHECKSUM=1 to install one anyway." >&2
    exit 1
  fi
  expected=$(awk -v name="$ASSET_NAME" '$2 == name || $2 == "*" name { print $1 }' "$TMP/SHA256SUMS")
  actual=$(sha256sum "$TMP/$ASSET_NAME" | awk '{ print $1 }')
  if [ -z "$expected" ] || [ "$expected" != "$actual" ]; then
    echo "Checksum mismatch for $ASSET_NAME: nothing was installed." >&2
    exit 1
  fi
  echo "Checksum verified."
fi

mkdir -p "$INSTALL_DIR"
chmod 755 "$TMP/$ASSET_NAME"
mv "$TMP/$ASSET_NAME" "$INSTALL_DIR/cerebro"

echo "cerebro installed to $INSTALL_DIR/cerebro"

case ":$PATH:" in
  *":$INSTALL_DIR:"*) ;;
  *)
    echo ""
    echo "$INSTALL_DIR is not in your PATH. Add it, for example:"
    echo "  echo 'export PATH=\"$INSTALL_DIR:\$PATH\"' >> ~/.bashrc"
    ;;
esac

echo ""
echo "Next step: run 'cerebro login' (username and password, or a token) and enter your gateway URL."
