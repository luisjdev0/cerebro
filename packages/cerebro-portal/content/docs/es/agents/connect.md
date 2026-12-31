# Conectar un asistente {#connect-an-assistant}

Los asistentes usan cerebro a través de [MCP](https://modelcontextprotocol.io). Hay dos formas de llegar: por HTTP en `/mcp` del gateway, o como un programa local por stdio.

En los ejemplos, cambia `https://tu-dominio` por la dirección de tu instancia.

## Iniciar sesión desde el cliente {#sign-in-from-the-client}

En claude.ai, ChatGPT, Cursor y otros clientes que agregan un conector por URL, agrega:

```
https://tu-dominio/mcp
```

El cliente abre una página de cerebro. Entra con tu usuario o, si ya tienes la sesión del portal abierta en ese navegador, confirma la conexión. El cliente recibe un token de sesión de tu usuario y lo renueva solo hasta que [cierras esa sesión](/docs/web-portal/account#sessions-and-access). Solo puede confirmar una sesión abierta en el portal; un token de la línea de comandos o de un conector no.

Funciona con OAuth y PKCE. Los clientes alojados exigen HTTPS, y el servidor debe tener `CEREBRO_PUBLIC_URL` definida; consulta [HTTPS](/docs/server/https). Un administrador puede limitar qué proveedores pueden registrarse con `OAUTH_REDIRECT_ALLOWLIST`.

## Enviar un token {#send-a-token}

Para Claude Code y scripts, envía un [token](/docs/concepts/users-groups-tokens#tokens) en un encabezado:

```bash
claude mcp add --transport http cerebro https://tu-dominio/mcp --header "Authorization: Bearer <token>"
```

Sin token ni inicio de sesión, el servidor responde `401`.

## Ejecutarlo localmente por stdio {#run-it-locally-over-stdio}

Las mismas herramientas pueden correr como un programa en tu máquina, que habla con las API. Necesita Python 3.11 o posterior y una copia del repositorio:

```bash
git clone https://github.com/luisjdev0/cerebro.git
cd cerebro
pip install ./packages/cerebro-clients ./packages/cerebro-mcp
```

Los paquetes `cerebro-*` no están publicados en PyPI: instálalos desde un clon, con todas las rutas en un mismo comando.

Después agrégalo a la configuración del cliente. Este es el formato de Claude Desktop:

```json
{
  "mcpServers": {
    "cerebro": {
      "command": "cerebro-mcp",
      "env": {
        "CEREBRO_MEMORY_URL": "https://tu-dominio/api/memory",
        "CEREBRO_DOCS_URL": "https://tu-dominio/api/docs",
        "CEREBRO_FLOWS_URL": "https://tu-dominio/api/flows",
        "CEREBRO_PLANNER_URL": "https://tu-dominio/api/planner",
        "CEREBRO_HOOKS_URL": "https://tu-dominio/api/hooks",
        "CEREBRO_CALENDAR_URL": "https://tu-dominio/api/calendar",
        "CEREBRO_AUTH_URL": "https://tu-dominio/api/auth",
        "CEREBRO_TOKEN": "<token>",
        "CEREBRO_AGENT_NAME": "claude-desktop"
      }
    }
  }
}
```

Si no indicas las URL ni el token, usa la sesión guardada por [`cerebro login`](/docs/cli/install#log-in). `CEREBRO_AGENT_NAME` es el nombre que queda en los logs.

## Qué puede hacer una conexión {#what-a-connection-can-do}

Las herramientas pueden hacer exactamente lo que permite el token. Dale a cada asistente su propio token con lo mínimo que necesita, y no uses el token raíz.

## Qué sigue {#next}

Agrega [el skill](/docs/agents/skill), para que el asistente sepa cuándo usar cada herramienta.
