# Contribuir y ampliar {#contributing-and-extending}

Puedes hacer un fork de cerebro y agregar lo que necesites, o enviar tu cambio de vuelta.

## Cómo contribuir {#contributing}

1. Haz un fork del repositorio y trabaja en una rama.
2. Escribe el código, los comentarios, los mensajes de commit y los de la línea de comandos en inglés. La excepción es la edición en español de este sitio.
3. Agrega pruebas y ejecuta las de lo que tocaste.
4. Anota el cambio en `CHANGELOG.md` y actualiza la documentación.
5. Abre un pull request. Se fusiona cuando las pruebas pasan y quien mantiene el proyecto lo aprueba.

Las convenciones están en `CLAUDE.md`.

## Ejemplo completo: un endpoint {#endpoint}

Supón que agregas `GET /contexts/{slug}/count`, la cantidad de recuerdos de un contexto.

```mermaid
flowchart TD
    a["api.py: modelo y ruta"] --> b["pruebas de cerebro-memory"]
    a --> c["memory_client.py"]
    c --> d["server.py: herramienta MCP"]
    c --> e["CLI: main.py y memory_commands.py"]
    a --> f["api-reference.json y Postman"]
    d --> g["skills/cerebro"]
```

| Paso | Archivo | Qué hacer |
|---|---|---|
| Migración | `packages/cerebro-memory/db/migrations/` | Solo si cambian los datos. Luego actualiza las páginas del [modelo de datos](/docs/architecture/data-model) |
| Endpoint | `packages/cerebro-memory/src/cerebro_memory/api.py` | Modelo de respuesta y ruta dentro de `create_app`, con `tags=["Contexts"]`, `summary`, `description` y una descripción por parámetro |
| Permisos | La misma ruta | `require_scope("read")`, el control de contexto y el filtro de lectura, para que nunca cuente lo que quien llama no puede ver |
| Pruebas | `packages/cerebro-memory/tests/` | Incluye a alguien que no debe verlo |
| Cliente | `packages/cerebro-clients/src/cerebro_clients/memory_client.py` | Un método, con prueba en `tests/test_memory_client.py` |
| Herramienta MCP | `packages/cerebro-mcp/src/cerebro_mcp/server.py` | Función `@_tool`, con prueba en `tests/test_server.py` |
| Comando | `packages/cerebro-cli/src/cerebro_cli/main.py`, `memory_commands.py` | Subparser en `_add_memory_subparser` y una función `cmd_` |
| Traducciones | `packages/cerebro-portal/content/docs/es/api-reference.json` | Resumen, descripción y parámetros en español |
| Colección | `python scripts/generate_postman.py` | Haz commit de `docs/postman/` |
| Skill y sitio | `skills/cerebro/`, `content/docs/` | Describe la herramienta y el comando |
| Changelog | `CHANGELOG.md` | Una línea bajo `Unreleased` |

Si el endpoint borra o corta algo sin ser un `DELETE`, agrégalo al conjunto `DESTRUCTIVE` de `src/docs/api/model.ts`, para que la referencia pregunte antes de probarlo.

## Agregar un módulo {#module}

1. Un paquete en `packages/` con su esquema, migraciones, `config.py` y `auth.py`.
2. Controles del token contra `cerebro_auth` que rechacen tokens revocados, apagados y vencidos.
3. Una migración de `cerebro-auth` que acepte el nombre del módulo nuevo en los permisos de tokens y grupos.
4. Un servicio en `compose.yaml` y una ruta en `gateway/Caddyfile`.
5. Su cliente, herramientas MCP y comandos.
6. Sus pantallas del portal, su servicio en la referencia de la API y en `scripts/generate_postman.py`, y su suite en el flujo de trabajo.
7. Una página de modelo de datos, y sus páginas en `PAGES` de `test_data_model_docs.py`.

## Licencia {#license}

cerebro está bajo la [licencia MIT](https://github.com/luisjdev0/cerebro/blob/main/LICENSE): puedes usarlo, cambiarlo y redistribuirlo, conservando el aviso de derechos de autor.
