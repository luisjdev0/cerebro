# Ciclo de una petición {#request-lifecycle}

Lo que pasa entre un cliente y la base de datos. Todos los caminos terminan en los mismos tres controles dentro de un servicio.

## Dentro de un servicio {#inside}

1. `get_principal` (`auth.py`) lee `Authorization: Bearer`. El token raíz se compara en tiempo constante y ahí termina. Cualquier otro se convierte en hash SHA-256 y se busca en `cerebro_auth`. Desconocido, revocado, apagado, vencido o de un usuario revocado da **401**.
2. Construye el `Principal`. Sin acceso al módulo da **403**.
3. `require_scope("read")` o `("write")` da **403** cuando falta el alcance.
4. La ruta aplica la restricción de contexto o categoría y la condición de propiedad. Las listas se filtran en SQL. Algo pedido por id que quien llama no puede ver responde **404**, igual que algo que no existe. Mira [autorización](/docs/architecture/authorization).

## Desde el portal {#portal}

```mermaid
sequenceDiagram
    participant S as Pantalla
    participant A as lib/api.ts
    participant G as gateway
    participant D as cerebro-docs
    participant P as PostgreSQL
    S->>A: api de /documents
    A->>G: GET /api/docs/documents con Bearer
    G->>D: GET /documents
    D->>P: token y usuario por hash (cerebro_auth)
    D->>D: require_scope read
    D->>P: SELECT con condiciones de categoría y dueño
    P-->>D: filas
    D-->>A: 200 JSON
    A-->>S: resultado tipado
```

`api<T>()` agrega el token de la entrada `cerebro.session` de `localStorage`. Un 401 termina la sesión en el navegador y vuelve a la pantalla de inicio de sesión. Las demás fallas se convierten en un `ApiError` con el `detail` del servidor.

## Desde un conector MCP {#mcp}

```mermaid
sequenceDiagram
    participant C as Conector
    participant G as gateway
    participant M as cerebro-mcp
    participant A as cerebro-auth
    participant V as cerebro-memory
    C->>G: POST /mcp con Bearer
    G->>M: reenvía
    M->>A: POST /login (resultado en caché 30 s)
    A-->>M: aceptado
    M->>V: herramienta memory_search, mismo token
    V->>V: get_principal, alcance, filtros
    V-->>M: JSON
    M-->>C: resultado compacto
```

El servidor MCP del gateway no tiene token propio. Una petición sin token recibe 401 con la dirección de los metadatos OAuth, que es como un conector descubre cómo [iniciar sesión](/docs/architecture/authentication#oauth).

## Desde la línea de comandos {#cli}

```mermaid
sequenceDiagram
    participant U as comando cerebro
    participant L as cerebro-clients
    participant G as gateway
    participant F as cerebro-flows
    U->>L: flow start CODE
    L->>L: resuelve URL y token (entorno, sesión guardada)
    L->>G: POST /api/flows/flows/CODE/start
    G->>F: POST /flows/CODE/start
    F->>F: get_principal, alcance write, propiedad
    F-->>L: run_id y primer paso
    L-->>U: resultado impreso
```

El servidor MCP local (stdio) sigue este mismo camino a través de `cerebro-clients`.

## El nombre del agente {#agent-name}

Los clientes envían `X-Agent-Name`. `cerebro-memory` solo lo respeta con el token raíz: con cualquier otro, el autor que se registra es el nombre del propio token, así nadie puede firmar como otro. Mira el [modelo de datos](/docs/architecture/data-model).
