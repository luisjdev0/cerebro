# What each role sees

Two questions are answered on every request: which parts you can open, and whose content you see there.

## The three levels

| Level | Modules, contexts, categories and projects | Whose content |
|---|---|---|
| `user` | What the token itself states; every module if it names none | Their own, plus reading what their groups name |
| `owner` | What their groups grant, optionally narrowed by the token | Their own and that of everyone who shares a group with them |
| `admin` | Everything, always: an administrator's token cannot be narrowed | Everyone's |

A token can narrow what a user's groups grant, never widen it. An `owner` with no group, and no access from elsewhere, can open nothing. The token's restriction applies also when the group grants a whole module.

## Passwords and the `user` level

A password session does not name modules of its own. A person with the `user` level therefore opens memory, documents, flows, the planner and the [calendar](/docs/concepts/calendar), and works there with what they created. [Hooks](/docs/concepts/hooks) are apart: only administrators have them. Someone with no group sees nothing of other people's.

## What a group gives the `user` level

When a group of theirs names categories (documents, flows), projects (planner), calendars or contexts (memory) one by one, a `user` can also read everything inside them, whoever created it: open, list, search, versions, diagrams, runs and counts.

- A group that gives a whole module without naming any opens nothing of other people's.
- It is read only. Editing, deleting, archiving, running a flow and acting on a run still need the content to be theirs.
- They can add content of their own to those categories and contexts.
- For a document that someone else owns, only the versions saved in a named category are shown.
- A token narrowed to some modules, contexts or categories gains nothing outside them.
- Removing the user from the group takes the access away at once.

## Project spaces

A planner project [owns a memory context and a document category](/docs/concepts/planner). Inside them, and only there, whoever can use the project has full access: read, add, edit, archive and delete, including what other people wrote, without being granted the context or category. This is a deliberate exception to the rules above.

Who can use the project: its creator, administrators, the members of a group that names the project (and has the planner module), and `owner`-level members of a group the creator is in.

The exception gives nothing else:

- The token still needs the memory or documents module, and `write` to change anything.
- A token narrowed to some modules, projects, contexts or categories gains nothing outside them. One that cannot use the planner gets no project access.
- A document can be edited by any member but moved to another category only by its owner.
- Leaving the group takes the access away at once.
- A context or category that a project only links to is not part of it.

## Content and containers

Memories, documents, flows and tasks belong to whoever created them, and the table above applies to them. Content created with the root token or by the master user has no owner, so only administrators see it.

Contexts, categories and projects are different: they are shared by everyone allowed to use them. Only the creator or an administrator can edit one; the members of a project can also edit the name and description of the context and category it owns.

A person with the `user` level is only shown, in lists and as search candidates, the contexts and categories they created, hold content in, or that a group of theirs names one by one, hidden ones included. Using one by its exact slug works as for anyone else. A slug that a group names can only be given to a new or renamed context or category by an administrator, and a group can only be given names that exist.

## What only administrators do

- Manage users, groups and tokens.
- Delete contexts and categories. A project is deleted by its creator or an administrator, and takes the context and category it owns with it, even if the creator is not an administrator.
- Read the logs and download a backup.

A service token that belongs to no user is `owner` or `admin`; to limit what an assistant can do, give it a token of a `user` or `owner` account.
