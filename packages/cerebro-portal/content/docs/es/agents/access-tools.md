# Herramientas de acceso {#access-tools}

Las herramientas `auth_*` administran usuarios, grupos y tokens. Requieren el nivel `admin`.

## Herramientas {#tools}

| Herramienta | Qué hace |
|---|---|
| `auth_create_user` | Crea un usuario: `name` y, opcionalmente, `email` y `access_level` |
| `auth_list_users` | Lista los usuarios |
| `auth_create_group` | Crea un grupo: `slug` y `name` |
| `auth_set_group_scopes` | Define los módulos de un grupo y, opcionalmente, sus contextos, categorías o proyectos. Reemplaza lo que había |
| `auth_add_group_member` | Agrega un usuario a un grupo |
| `auth_create_token` | Crea un token para un `user`, o un token de servicio con un `access_level` (`owner` o `admin`). El de un administrador no se puede acotar a módulos ni alcances |
| `auth_list_tokens` | Lista los tokens, sin secretos |
| `auth_revoke_token` | Revoca un token para siempre |

## Cuidado {#care}

Estas herramientas dan acceso real a otros. El asistente debe usarlas solo cuando tú lo pidas.

Ninguna herramienta maneja contraseñas: una contraseña no debe pasar por un modelo. Defínela en el portal o con `cerebro user set-password`.

> El secreto de un token nuevo aparece una vez en la conversación. Si no lo quieres ahí, crea el token en el [portal](/docs/web-portal/administration#tokens).
