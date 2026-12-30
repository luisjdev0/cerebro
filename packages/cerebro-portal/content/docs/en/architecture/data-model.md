# Data model

One PostgreSQL 17 with pgvector, with a schema per service. There are no foreign keys between schemas: an owner is stored as a user id and checked by the application.

## Schemas

```diagram
cerebro_memory :: contexts | memories | memory_edges | context_preferences | disambiguation_log | audit_log
cerebro_docs :: categories | documents | document_versions | slug_redirects
cerebro_flows :: flow_categories | flow_definitions | flow_definition_versions | flow_runs | flow_run_events
cerebro_auth :: users | groups | user_groups | group_scopes | api_tokens | oauth_clients | oauth_codes | oauth_refresh_tokens
```

## Memory

| Table | Holds |
|---|---|
| `contexts` | A project, domain, person or organization that memories belong to |
| `memories` | Type, title, content, importance, status, its embedding and its owner. A new version of the content is a new row that supersedes the old one |
| `memory_edges` | Typed relationships between two memories |
| `context_preferences` | Weights learned from resolved ambiguities |
| `disambiguation_log` | Each automatic or pending choice of context |
| `audit_log` | Which agent did what |

## Documents

| Table | Holds |
|---|---|
| `categories` | Where documents live; a category can be hidden |
| `documents` | The whole Markdown, its slug, status, owner and a search vector kept by the database |
| `document_versions` | A copy of the document before each change |
| `slug_redirects` | Old addresses of moved documents |

## Flows

| Table | Holds |
|---|---|
| `flow_categories` | Categories, and the prefix of the flow codes |
| `flow_definitions` | A flow: code, name, current version and owner |
| `flow_definition_versions` | The YAML of every version |
| `flow_runs` | Which version a run started with and how it ended |
| `flow_run_events` | The history of each run, in order |

## Access

| Table | Holds |
|---|---|
| `users`, `groups`, `user_groups` | People, teams and who is in which |
| `group_scopes` | What a group opens |
| `api_tokens` | Hashes of API and session tokens, with their limits and expiry |
| `oauth_clients`, `oauth_codes`, `oauth_refresh_tokens` | Connectors |
