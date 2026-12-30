# The skill

Connecting gives an assistant the tools. The skill teaches it when and how to use them.

## What it says

- Search cerebro before saying it does not know something about you, and never invent memories, documents or flow steps.
- At the start of a conversation, look for the context it needs.
- Choose between memory, a document and a flow.
- Report errors as they are, and tell apart what was found, what is not saved and what could not be checked.
- Manage users and tokens only when you ask for it.

## Where it is

In the repository, under `skills/cerebro/`: the file `SKILL.md` and one reference per module in `references/`.

## Install it

The skill is a folder, not part of the server, so you add it to each assistant yourself.

- **Claude Code**: copy `skills/cerebro` into your skills folder, such as `~/.claude/skills/`.
- **claude.ai**: compress the folder into a ZIP file and upload it in the settings of skills.
- **Other clients**: paste the content of `SKILL.md` into the instructions of the assistant.

An uploaded copy does not update by itself. Upload it again after you update cerebro, if the skill changed.
