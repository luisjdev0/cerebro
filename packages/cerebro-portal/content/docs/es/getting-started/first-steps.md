# Conectar y dar los primeros pasos {#connect-and-take-the-first-steps}

Inicia sesión en el portal, conecta un asistente y guarda las primeras cosas.

En los ejemplos, cambia `https://tu-dominio` por la dirección de tu instancia (`http://localhost:8080` en la máquina donde se ejecuta).

## Conectar un asistente {#connect-an-assistant}

El gateway ofrece las herramientas en `/mcp`. Hay dos formas de entrar.

**Iniciar sesión desde el cliente.** En claude.ai, ChatGPT, Cursor y otros clientes que agregan un conector por URL, agrega `https://tu-dominio/mcp`. Se abre una página de cerebro; entra con tu usuario o, si ya tienes la sesión del portal abierta en ese navegador, confirma la conexión. Estos clientes suelen exigir HTTPS.

**Enviar un token.** Para Claude Code y scripts:

```bash
claude mcp add --transport http cerebro https://tu-dominio/mcp --header "Authorization: Bearer <token>"
```

Sin ninguna de las dos, el servidor responde `401`.

## Instalar la herramienta de línea de comandos {#install-the-command-line-tool}

En Linux (amd64):

```bash
curl -fsSL https://tu-dominio/install/install.sh | sh
```

En Windows (PowerShell):

```powershell
irm https://tu-dominio/install/install.ps1 | iex
```

Después inicia sesión una vez. Te pide la contraseña y la sesión queda recordada:

```bash
cerebro login --url https://tu-dominio --user <name>
```

Si ejecutas `cerebro` solo, se abre un menú con todo lo que puede hacer.

## Crear un token {#create-a-token}

Con un token se identifica un script o un agente. Los administradores los crean en el portal, en **Administración › Tokens**, o con la línea de comandos:

```bash
cerebro token create my-agent --scopes read,write --access-level admin --modules memory,docs,flows
```

El secreto se muestra una sola vez. Ese ejemplo alcanza todo; consulta [qué ve cada rol](/docs/concepts/roles) para darle menos.

## Probarlo {#try-it}

Pídele al asistente, con tus palabras:

1. "Crea un contexto de memoria para este proyecto y recuerda que desplegamos los viernes."
2. "Guarda estas notas como un documento."
3. En una conversación nueva: "¿Cuándo desplegamos?". Debería buscar en la memoria y encontrar la respuesta.

Luego míralo en el portal: la memoria está en **Memoria › Registros** y el documento en **Documentos**.

## Qué sigue {#next}

- [Los cuatro tipos de memoria](/docs/concepts/memory-kinds)
- [Cómo se ejecuta un flujo](/docs/concepts/how-a-flow-runs)
- [Usuarios, grupos y tokens](/docs/concepts/users-groups-tokens)
