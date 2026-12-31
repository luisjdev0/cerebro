# What is cerebro

Self-hosted services that give an AI model memory, documents, step-by-step workflows and a project planner that last beyond one conversation.

A model reaches them through [MCP](https://modelcontextprotocol.io). People use a web portal and a command line tool. You run your own instance: clone the repository, start it, and change it if you want to. The code is [on GitHub](https://github.com/luisjdev0/cerebro) under the MIT license.

## Three kinds of content

They are kept apart on purpose, so that each stays good at its job.

| | Memory | Documents | Flows |
|---|---|---|---|
| Holds | Short, distilled facts, preferences, decisions and events | Complete Markdown, never summarized | Procedures with decisions and approval checkpoints |
| Usually written by | The assistant, from what you tell it | You, or the assistant with the full text | You, or the assistant, in YAML |
| Read | By search, to recall what matters now | When the exact text is needed | One step at a time, while doing the work |

## Which one do I want?

- "Remember that I prefer short answers" or "We chose PostgreSQL because of its full-text search" is a [memory](/docs/concepts/memory).
- A deployment guide, meeting minutes or a specification, where the wording matters, is a [document](/docs/concepts/documents).
- An incident response or an onboarding checklist, with an order of steps, is a [flow](/docs/concepts/how-a-flow-runs).
- Work to follow over weeks, with its stages and what is left to do, is a [project of the planner](/docs/concepts/planner).
- Something the server must do at a set time, such as calling a webhook or running a script, is a [hook](/docs/concepts/hooks), which administrators manage.
- An appointment, or seeing the dates of your work next to your other calendars, is the [calendar](/docs/concepts/calendar).

A memory can point at a document instead of copying it, with an address such as `cerebro-docs://category/slug`.

## What it is not

- It is not a model or a chat application. You bring your own assistant.
- It is not a hosted service. Nothing runs unless you deploy it.
- It does not record your conversations. Only what is explicitly saved is there later.
- It is not a secrets manager. Memory rejects content that looks like a password or a key; save a reference such as `secret://production/database` instead. Documents are not filtered, so keep secrets out of them.

## How the pieces fit

```
assistant / CLI / browser
          |
       gateway            one port
          |-- /api/memory  /api/docs  /api/flows  /api/planner  /api/hooks  /api/calendar  /api/auth
          |-- /mcp         tools for assistants
          |-- /docs/api    interactive API reference
          |-- /docs        this documentation
          `-- /            web portal
```

All services share one PostgreSQL database, each with its own schema. Flows also use Redis to remember where each run is. [Users, groups and tokens](/docs/concepts/users-groups-tokens) decide who can see what.
