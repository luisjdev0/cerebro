# Instalar e iniciar sesión {#install-and-log-in}

El comando `cerebro` hace desde una terminal casi todo lo que hace el portal.

## Instalar el binario {#install-the-binary}

En Linux (amd64):

```bash
curl -fsSL https://tu-dominio/install/install.sh | sh
```

En Windows (PowerShell):

```powershell
irm https://tu-dominio/install/install.ps1 | iex
```

El script descarga la última versión publicada en GitHub. El script solo instala el binario si coincide con el archivo `SHA256SUMS` de la publicación; las anteriores a 4.0 no lo tienen, y `CEREBRO_SKIP_CHECKSUM=1` las instala igualmente. Queda en `~/.local/bin` en Linux, o en `.cerebro\bin` de tu carpeta de usuario en Windows. `CEREBRO_INSTALL_DIR` cambia la carpeta en Linux, y `CEREBRO_REPO` apunta a las versiones de un fork.

## Desde el código fuente {#from-the-source}

En otros sistemas, como macOS, instálalo con Python 3.11 o posterior:

```bash
git clone https://github.com/luisjdev0/cerebro.git
cd cerebro
pip install ./packages/cerebro-clients ./packages/cerebro-memory ./packages/cerebro-cli
```

Los paquetes `cerebro-*` no están publicados en PyPI: instálalos desde un clon, con todas las rutas en un mismo comando.

## Iniciar sesión {#log-in}

Con usuario y contraseña:

```bash
cerebro login --url https://tu-dominio --user <name>
```

O con un token:

```bash
cerebro login --url https://tu-dominio --token <token>
```

Te pide la contraseña. En scripts puede venir de `--password-stdin` o de la variable `CEREBRO_PASSWORD`. La sesión se guarda en `~/.cerebro/config.json` y dura hasta que ejecutas `cerebro logout` o se revoca.

## Menús {#menus}

Ejecutar `cerebro`, o un módulo como `cerebro docs`, abre un menú. Los argumentos que omites se te preguntan. `--no-interactive`, o `CEREBRO_NO_INTERACTIVE=1`, lo desactiva.

## Variables de entorno {#environment-variables}

Tienen prioridad sobre la sesión guardada:

| Variable | Contenido |
|---|---|
| `CEREBRO_TOKEN` | El token que se envía |
| `CEREBRO_MEMORY_URL` | Dirección de la API de memoria, como `https://tu-dominio/api/memory` |
| `CEREBRO_DOCS_URL` | Dirección de la API de documentos |
| `CEREBRO_FLOWS_URL` | Dirección de la API de flujos |
| `CEREBRO_AUTH_URL` | Dirección de la API de autenticación |

Agrega `--help` a cualquier comando para ver sus opciones.
