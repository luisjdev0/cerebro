# Install and log in

The `cerebro` command does from a terminal most of what the portal does.

## Install the binary

On Linux (amd64):

```bash
curl -fsSL https://your-domain/install/install.sh | sh
```

On Windows (PowerShell):

```powershell
irm https://your-domain/install/install.ps1 | iex
```

The script downloads the latest release from GitHub. It goes to `~/.local/bin` on Linux, or `.cerebro\bin` in your user folder on Windows. `CEREBRO_INSTALL_DIR` changes the folder on Linux, and `CEREBRO_REPO` points to the releases of a fork.

## From the source

On other systems, such as macOS, install it with Python 3.11 or later:

```bash
git clone https://github.com/luisjdev0/cerebro.git
cd cerebro
pip install ./packages/cerebro-clients ./packages/cerebro-memory ./packages/cerebro-cli
```

## Log in

With a user and password:

```bash
cerebro login --url https://your-domain --user <name>
```

Or with a token:

```bash
cerebro login --url https://your-domain --token <token>
```

The password is asked for. In scripts it can come from `--password-stdin` or the variable `CEREBRO_PASSWORD`. The login is saved in `~/.cerebro/config.json` and lasts until you run `cerebro logout` or the session is revoked.

## Menus

Running `cerebro`, or a module such as `cerebro docs`, opens a menu. Arguments you leave out are asked for. `--no-interactive`, or `CEREBRO_NO_INTERACTIVE=1`, turns this off.

## Environment variables

They win over the saved login:

| Variable | Content |
|---|---|
| `CEREBRO_TOKEN` | The token to send |
| `CEREBRO_MEMORY_URL` | Address of the memory API, such as `https://your-domain/api/memory` |
| `CEREBRO_DOCS_URL` | Address of the documents API |
| `CEREBRO_FLOWS_URL` | Address of the flows API |
| `CEREBRO_AUTH_URL` | Address of the authentication API |

Add `--help` to any command to see its options.
