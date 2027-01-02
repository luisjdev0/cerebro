# Connect an assistant

Assistants use cerebro through [MCP](https://modelcontextprotocol.io). There are two ways to reach it: over HTTP at the gateway's `/mcp`, or as a local program over stdio.

In the examples, replace `https://your-domain` with the address of your instance.

## Sign in from the client

For claude.ai, ChatGPT, Cursor and other clients that add a connector by URL, add:

```
https://your-domain/mcp
```

The client opens a cerebro page. Sign in with your user, or confirm the connection if you are already signed in to the portal in that browser. The client gets a session token of your user and renews it by itself until you [close that session](/docs/web-portal/account#sessions-and-access). Only a sign-in made in the portal can confirm; a command line or connector token cannot.

This works through OAuth with PKCE. Hosted clients require HTTPS, and the server should have `CEREBRO_PUBLIC_URL` set; see [HTTPS](/docs/server/https). An administrator can limit which providers may register with `OAUTH_REDIRECT_ALLOWLIST`.

## Send a token

For Claude Code and scripts, send a [token](/docs/concepts/users-groups-tokens#tokens) in a header:

```bash
claude mcp add --transport http cerebro https://your-domain/mcp --header "Authorization: Bearer <token>"
```

Without a token or a sign-in, the server answers `401`.

## Run it locally over stdio

The same tools can run as a program on your machine, which talks to the APIs. It needs Python 3.11 or later and a copy of the repository:

```bash
git clone https://github.com/luisjdev0/cerebro.git
cd cerebro
pip install ./packages/cerebro-clients ./packages/cerebro-mcp
```

The `cerebro-*` packages are not published on PyPI: install them from a clone, with all the paths in one command.

Then add it to the client's configuration. This is the format of Claude Desktop:

```json
{
  "mcpServers": {
    "cerebro": {
      "command": "cerebro-mcp",
      "env": {
        "CEREBRO_MEMORY_URL": "https://your-domain/api/memory",
        "CEREBRO_DOCS_URL": "https://your-domain/api/docs",
        "CEREBRO_FLOWS_URL": "https://your-domain/api/flows",
        "CEREBRO_PLANNER_URL": "https://your-domain/api/planner",
        "CEREBRO_HOOKS_URL": "https://your-domain/api/hooks",
        "CEREBRO_CALENDAR_URL": "https://your-domain/api/calendar",
        "CEREBRO_AUTH_URL": "https://your-domain/api/auth",
        "CEREBRO_TOKEN": "<token>",
        "CEREBRO_AGENT_NAME": "claude-desktop"
      }
    }
  }
}
```

If you leave the URLs and the token out, it uses the login saved by [`cerebro login`](/docs/cli/install#log-in). `CEREBRO_AGENT_NAME` is the name recorded in the logs.

## What a connection can do

The tools can do exactly what the token allows. Give each assistant its own token with the least it needs, and do not use the root token.

## Next

Add [the skill](/docs/agents/skill), so the assistant knows when to use each tool.
