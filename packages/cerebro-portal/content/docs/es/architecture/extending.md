# Contribuir y extender {#contributing-and-extending}

Puedes hacer un fork de cerebro y agregar lo que necesites, o enviar tu cambio de vuelta.

## Cómo contribuir {#contributing}

1. Haz un fork del repositorio y trabaja en una rama.
2. Escribe en inglés el código, los comentarios, los mensajes de commit y los de la línea de comandos. La única excepción es la edición en español de esta documentación.
3. Agrega pruebas y ejecuta las de lo que tocaste.
4. Anota el cambio en `CHANGELOG.md` y actualiza la documentación.
5. Abre un pull request. Llega a la rama principal cuando las pruebas pasan y el responsable lo aprueba.

## Agregar un endpoint {#endpoint}

1. Una migración, si cambian los datos.
2. El endpoint en `api.py`, con `summary`, `description`, una etiqueta de recurso y una descripción para cada parámetro y campo.
3. Sus textos en español en `packages/cerebro-portal/content/docs/es/api-reference.json`.
4. El método en `cerebro-clients`, y la herramienta MCP y el comando si corresponde.
5. La colección de Postman, con `python scripts/generate_postman.py`.
6. La skill en `skills/cerebro/`, cuando cambia una herramienta.

Si borra o corta algo sin ser un `DELETE`, agrégalo al conjunto `DESTRUCTIVE` de `src/docs/api/model.ts`, para que la referencia pregunte antes de probarlo.

## Agregar un módulo {#module}

1. Un paquete en `packages/` con su propio esquema, migraciones y `config.py`.
2. La revisión de tokens contra `cerebro_auth`, rechazando los revocados, desactivados y vencidos.
3. Una migración en `cerebro-auth` que acepte el nombre del módulo nuevo en los permisos de grupos y tokens.
4. Un servicio en `compose.yaml` y una ruta en `gateway/Caddyfile`.
5. Su cliente, sus herramientas MCP y sus comandos.
6. Sus pantallas en el portal, su servicio en la referencia de la API y en el generador de Postman, y sus pruebas en el flujo de trabajo.

El resto de las convenciones están en `CLAUDE.md`.

## Licencia {#license}

cerebro tiene [licencia MIT](https://github.com/luisjdev0/cerebro/blob/main/LICENSE): puedes usarlo, modificarlo y redistribuirlo, conservando el aviso de copyright.
