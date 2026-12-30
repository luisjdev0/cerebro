# Connect and take the first steps

Sign in to the portal, connect an assistant, and save the first things.

In the examples, replace `https://your-domain` with the address of your instance (`http://localhost:8080` on the machine that runs it).

## Connect an assistant

The gateway serves the tools at `/mcp`. There are two ways in.

**Sign in from the client.** For claude.ai, ChatGPT, Cursor and other clients that add a connector by URL, add `https://your-domain/mcp`. A cerebro page opens; sign in with your user, or confirm the connection if you are already signed in to the portal in that browser. These clients usually require HTTPS.

**Send a token.** For Claude Code and scripts:

```bash
claude mcp add --transport http cerebro https://your-domain/mcp --header "Authorization: Bearer <token>"
```

Without either, the server answers `401`.

## Install the command line tool

On Linux (amd64):

```bash
curl -fsSL https://your-domain/install/install.sh | sh
```

On Windows (PowerShell):

```powershell
irm https://your-domain/install/install.ps1 | iex
```

Then log in once. The password is asked for, and the login is remembered:

```bash
cerebro login --url https://your-domain --user <name>
```

Running `cerebro` on its own opens a menu with everything it can do.

## Create a token

A token is how a script or an agent identifies itself. Administrators create them in the portal, under **Administration › Tokens**, or with the command line:

```bash
cerebro token create my-agent --scopes read,write --access-level admin --modules memory,docs,flows
```

The secret is shown once. That example can reach everything; see [what each role sees](/docs/concepts/roles) to give it less.

## Try it

Ask the assistant, in your own words:

1. "Create a memory context for this project and remember that we deploy on Fridays."
2. "Save these notes as a document."
3. In a new conversation: "When do we deploy?" It should search memory and find the answer.

Then look in the portal: the memory is under **Memory › Records** and the document under **Documents**.

## Next

- [The four kinds of memory](/docs/concepts/memory-kinds)
- [How a flow runs](/docs/concepts/how-a-flow-runs)
- [Users, groups and tokens](/docs/concepts/users-groups-tokens)
