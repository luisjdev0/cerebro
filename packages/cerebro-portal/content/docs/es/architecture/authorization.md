# Autorización {#authorization}

Lo que puede hacer alguien ya autenticado. Las reglas están en el `auth.py` de cada servicio (`get_principal`) y en los filtros de cada ruta. Se aplican dos barreras, una tras otra: **qué es visible** (módulos, alcances, contextos, categorías o proyectos) y **de quién es**.

## Niveles {#levels}

Un token de un usuario toma el `access_level` del usuario. Un token sin usuario lleva el suyo.

| Nivel | Contextos, categorías y proyectos | Propiedad |
|---|---|---|
| `admin` | Todos: cada módulo, contexto y categoría. A un administrador nunca se le acota | Ve y cambia todo |
| `owner` | Unión de los alcances de sus grupos, reducida por el token | El contenido de quienes comparten un grupo con él, y el suyo |
| `user` | Los valores del propio token | Solo lo suyo, más la lectura que dan los grupos |

## Cómo se construye el principal {#principal}

```mermaid
flowchart TD
    start["Token Bearer"] --> root{"¿Token raíz?"}
    root -->|"sí"| all["Todo, sin base de datos"]
    root -->|"no"| row{"¿Fila del token válida y usuario activo?"}
    row -->|"no"| e401["401"]
    row -->|"sí"| level{"Nivel del usuario o del token"}
    level -->|"admin"| adm["Todos los módulos, sin límites de alcance"]
    level -->|"owner"| own["Unión de alcances de grupos, reducida por el token"]
    level -->|"user"| usr["Módulos y alcances del token"]
    adm & own & usr --> mod{"¿Módulo permitido?"}
    mod -->|"no"| e403["403"]
    mod -->|"sí"| filt["owner_filter y read_filter"]
```

- Al combinar grupos, un permiso sin restricción gana sobre una lista: con más grupos el acceso solo crece.
- Un token solo puede reducir lo que tiene su usuario, nunca ampliarlo. Su lista se aplica sobre la unión de los grupos, también cuando un grupo concede el módulo entero, y una lista `null` en un token nunca la amplía.
- Para un `user` con cuenta de usuario, `allowed_modules` vacío (nulo) significa todos los módulos. Un token de servicio es `owner` o `admin` (los `user` antiguos siguen funcionando) y necesita una lista explícita salvo que sea `admin`.
- Una lista de módulos o unos `module_scopes` guardados en un token de administrador se ignoran, y `POST /tokens` se niega a crearlo.
- `read` y `write` vienen de los `scopes` del token. Con nivel `admin`, memory y docs agregan el alcance `admin`; flows revisa el nivel directamente. Una acción destructiva de administrador exige además `write`, así que un token de solo lectura de un administrador lee y no cambia nada.

## Propiedad {#ownership}

`owner_user_id` en recuerdos, documentos, definiciones de flujo y tareas registra quién los creó.

| Quien llama | `owner_filter` |
|---|---|
| Raíz o admin | Ninguno: sin condición |
| `owner` | `user_id_in`: los miembros de sus grupos, incluido él |
| `user` | `user_id`: solo lo suyo |

El contenido sin dueño (creado por el token raíz o uno de servicio) no coincide con ningún filtro de dueño. Además de los admins, solo puede leerlo un `user` cuyo grupo nombre su contexto o categoría.

## Leer lo que comparte un grupo {#shared}

Un `user` también **lee** los contextos, categorías y proyectos que uno de sus grupos nombra uno por uno. Un permiso de grupo sobre un módulo entero no agrega nada aquí, y la lista del propio token sigue limitándolo. `Principal.read_filter` los agrega como condición extra (`or_contexts`, o su equivalente para categorías). Escribir sigue exigiendo ser el dueño.

## Espacios de proyecto {#project-spaces}

El único lugar donde quien llama cambia lo que no es suyo. Un contexto o categoría con `project_slug` pertenece a un proyecto del planner; el `get_principal` de memory y docs pone en `space_contexts` / `space_categories` los de los proyectos que puede usar (`_resolve_project_spaces`): los que creó, los que nombra en `planner.projects` un grupo suyo con el módulo planner o, para un `owner`, los creados por alguien con quien comparte un grupo. Escribir sin que nada nombre el proyecto (cualquier usuario del planner puede agregar una tarea a un proyecto por su slug exacto) no cuenta.

El orden importa para acotar. El token debe poder usar el planner y ese proyecto; para un `owner` los espacios se suman a lo que conceden los grupos **antes** de que las listas del token lo acoten; `allowed_contexts` / `allowed_categories` se intersectan al final. `admin` y raíz no necesitan nada de esto.

Memory los agrega a `read_filter` y `write_filter`; docs a su filtro de lectura y al control de propiedad de `require_document`. Lo que aprende el Context Engine sigue usando `owner_filter`. Archivar, eliminar, poner caducidad o cambiar el slug de un contenedor propio responde 409 a todos: lo hace el planner junto con el proyecto, mediante las funciones SQL que publica cada módulo (`project_space_create`, `_archive`, `_count`, `_delete`), dentro de la transacción del planner.

Agregar contenido por slug exacto no está limitado (ver [Contenedores](#containers)), así que alguien ajeno al proyecto aún puede escribir en su contexto o categoría; no puede leer ni cambiar lo que otros escribieron ahí.

## Programaciones {#hooks}

`cerebro-hooks` es solo para administradores, también para leer (`cerebro_hooks.auth.get_principal`): el token raíz, o un principal de nivel `admin`. Nada se filtra por propietario y los grupos no conceden nada en ellas. Un token cuya propia lista de módulos no incluye `hooks` se rechaza, porque un token acota. Todo cambio, prueba y ejecución necesita además `write` (`require_write`).

## Calendario {#calendar}

Los calendarios son personales, la única excepción a los niveles: un calendario y sus eventos solo los lee y escribe el usuario que es su dueño (`cerebro_calendar.items.visible_condition`). Un `admin` y un `owner` reciben el mismo `404` que cualquiera, y ningún grupo nombra un calendario. El token raíz y los tokens de administrador sin usuario solo alcanzan los calendarios sin dueño. Un token puede limitarse a algunos calendarios de su usuario, y la puerta de módulo se aplica como en todas partes. Las fechas de otros módulos se piden a las funciones que estos publican, con sus propias reglas. El enlace de suscripción no pide token: el secreto de su ruta es la credencial y muestra el calendario de su dueño en ese momento; deja de funcionar si la cuenta se desactiva. Un token limitado no puede leerlo ni cambiarlo.

## Respuestas ante lo prohibido {#responses}

| Caso | Respuesta |
|---|---|
| Falta el alcance o el módulo | 403 |
| Pedir un contexto o categoría fuera del token | 403 |
| Algo por id que quien llama no puede ver | 404, como si no existiera |
| Algo que solo puede leer, en una escritura | 403 |
| Una ejecución de flujo fuera de su alcance | 404 |

El control de propiedad de un elemento se hace antes que el de contexto, así un 403 nunca revela que algo existe.

## Contenedores {#containers}

**Listados.** A un `user` con cuenta de usuario solo se le informa de los contenedores que creó, en los que tiene contenido o que un grupo nombra (`listed_condition`, aplicada también a los candidatos del Context Engine). Escribir por slug exacto no se limita con esto.

**Slugs reservados.** Un slug nombrado en el `module_scopes` de cualquier grupo solo puede dárselo un admin a un contenedor nuevo o renombrado (`require_unreserved`), y `POST /groups/{slug}/scopes` se niega a agregar un slug que no existe (`cerebro_auth.grants`).

Los contextos, las categorías y los proyectos tienen `created_by_user_id`. Solo ese usuario o un admin pueden modificarlos o borrarlos (`Principal.may_modify`): compartir grupo como `owner` no basta. Uno sin creador es solo para admins. Agregar contenido a un contenedor no es modificarlo.

## Administración {#administration}

Usuarios, grupos, tokens y respaldo solo los sirve `cerebro-auth`, y exigen el nivel `admin` (su `require_admin` exige además `write` en todo lo que no sea una lectura; cambiar una contraseña también). La cuenta propia está en `/me`, donde escribir requiere un token de sesión.
