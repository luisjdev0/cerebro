# Authorization {#authorization}

What an authenticated caller may do. The rules are in the `auth.py` of each service (`get_principal`) and in the filters of each route. Two gates apply, one after the other: **what is visible** (modules, scopes, contexts, categories or projects) and **who owns it**.

## Levels {#levels}

A token of a user takes the user's `access_level`. A token without a user carries its own.

| Level | Contexts, categories and projects | Ownership |
|---|---|---|
| `admin` | All: every module, context and category. Administrators are never scoped | Sees and changes everything |
| `owner` | Union of the scopes of their groups, narrowed by the token | Content of everyone who shares a group with them, and their own |
| `user` | The token's own values | Only their own, plus the reading granted by groups |

## How the principal is built {#principal}

```mermaid
flowchart TD
    start["Bearer token"] --> root{"Root token?"}
    root -->|"yes"| all["Everything, no database"]
    root -->|"no"| row{"Token row valid and user active?"}
    row -->|"no"| e401["401"]
    row -->|"yes"| level{"Level of user or token"}
    level -->|"admin"| adm["Every module, no scope limits"]
    level -->|"owner"| own["Union of group scopes, narrowed by the token"]
    level -->|"user"| usr["Modules and scopes of the token"]
    adm & own & usr --> mod{"Module allowed?"}
    mod -->|"no"| e403["403"]
    mod -->|"yes"| filt["owner_filter and read_filter"]
```

- Combining groups, an unrestricted grant wins over a list: access only grows with groups.
- A token can only narrow what its user has, never widen it. Its list applies on top of the group union, also when a group grants the whole module, and a `null` list in a token never widens it.
- For a `user` with a user account, `allowed_modules` empty (null) means every module. A service token is `owner` or `admin` (older `user` ones keep working) and needs an explicit list unless it is `admin`.
- A module list or `module_scopes` stored on an admin token is ignored, and `POST /tokens` refuses to create one.
- `read` and `write` come from the token's `scopes`. For an `admin` level, memory and docs add the `admin` scope; flows checks the level itself. A destructive admin action also needs `write`, so a read-only token of an admin reads and changes nothing.

## Ownership {#ownership}

`owner_user_id` on memories, documents, flow definitions and tasks records who created them.

| Caller | `owner_filter` |
|---|---|
| Root or admin | None: no condition |
| `owner` | `user_id_in`: the members of their groups, including them |
| `user` | `user_id`: only theirs |

Content with no owner (created by root or a service token) does not match any owner filter. Besides admins, only a `user` whose group names its context or category can read it.

## Reading what a group shares {#shared}

A `user` also **reads** the contexts, categories and projects that one of their groups names one by one. A group grant for a whole module adds nothing here, and the token's own list still narrows it. `Principal.read_filter` adds them as an extra condition (`or_contexts`, or its equivalent for categories). Writing still requires ownership.

## Project spaces {#project-spaces}

The one place where a caller changes what they do not own. A context or category with `project_slug` belongs to a planner project; `get_principal` of memory and docs puts in `space_contexts` / `space_categories` those of the projects the caller can use (`_resolve_project_spaces`): created by them, named in `planner.projects` by a group of theirs that has the planner module, or, for an `owner`, created by someone who shares a group with them. Writing without naming a project (any planner user can add a task to a project by its exact slug) does not count.

Order matters for narrowing. The token must be able to use the planner and that project; for an `owner` the spaces are added to what the groups grant **before** the token's own lists narrow it; `allowed_contexts` / `allowed_categories` are intersected last. `admin` and root need none of it.

Memory adds them to `read_filter` and `write_filter`; docs to its read filter and to the ownership check of `require_document`. What the Context Engine learns keeps using `owner_filter`. Archiving, deleting, expiring or renaming the slug of an owned container answers 409 for everyone: the planner does it with the project, through the SQL functions each module publishes (`project_space_create`, `_archive`, `_count`, `_delete`), inside the planner's own transaction.

Adding content by exact slug is not limited (see [Containers](#containers)), so someone outside the project can still write into its context or category; they cannot read or change what others wrote there.

## Hooks {#hooks}

`cerebro-hooks` is for administrators only, reads included (`cerebro_hooks.auth.get_principal`): the root token, or a principal of level `admin`. Nothing is filtered by owner, and groups grant nothing in it. A token whose own module list leaves out `hooks` is refused, because a token narrows. Every change, test and run also needs `write` (`require_write`).

## Calendar {#calendar}

Calendars are personal, the one exception to the levels: a calendar and its events are read and written only by the user who owns it (`cerebro_calendar.items.visible_condition`). An `admin` and an `owner` get the same `404` as anyone else, and no group names a calendar. The root token and administrator tokens with no user reach only calendars with no owner. A token may be narrowed to some of its user's calendars, and the module gate applies as everywhere. Dates of other modules are asked of the functions they publish, under their own rules. The subscription link takes no token: the secret in its path is the credential and shows its owner's calendar at that moment; it stops working when the account is deactivated. A limited token can neither read nor change it.

## Answers to what is forbidden {#responses}

| Case | Answer |
|---|---|
| Missing scope or module | 403 |
| Asking for a context or category outside the token | 403 |
| Something by id that the caller cannot see | 404, as if it did not exist |
| Something the caller can only read, on a write | 403 |
| A flow run outside the caller's scope | 404 |

The ownership check of a single item runs before the context check, so a 403 never reveals that something exists.

## Containers {#containers}

**Listing.** A `user` with a user account is only told about the containers they created, hold content in, or that a group names (`listed_condition`, also applied to the candidates of the Context Engine). Writing by exact slug is not limited by this.

**Reserved slugs.** A slug named in any group's `module_scopes` can only be given to a new or renamed container by an admin (`require_unreserved`), and `POST /groups/{slug}/scopes` refuses to add a slug that does not exist (`cerebro_auth.grants`).

Contexts, categories and projects have `created_by_user_id`. Only that user or an admin may modify or delete them (`Principal.may_modify`): being in the same group as an `owner` is not enough. One with no creator is admin only. Adding content to a container is not modifying it.

## Administration {#administration}

Users, groups, tokens and backup are served only by `cerebro-auth`, and require the `admin` level (`require_admin` there also asks for `write` on anything but a read; setting a password asks for it too). A user's own account is under `/me`, where writing requires a session token.
