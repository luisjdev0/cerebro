# Instalar y ejecutar {#install-and-run}

Todo el conjunto se ejecuta con Docker Compose detrás de un solo puerto.

## Requisitos {#requirements}

- Docker Engine 25 o posterior, con el plugin Compose.
- Git, para clonar el repositorio.

## Levantarlo {#start-it}

```bash
git clone https://github.com/luisjdev0/cerebro.git
cd cerebro
cp .env.example .env
```

Edita `.env` antes del primer arranque:

| Variable | Qué poner |
|---|---|
| `API_TOKEN` | Una cadena larga y aleatoria, por ejemplo de `openssl rand -hex 32`. Es el token raíz: acceso total a todo. Obligatorio: los servicios no arrancan si está vacío, tiene menos de 16 caracteres o es un valor `change-me`. |
| `POSTGRES_PASSWORD` | Otra cadena aleatoria. Defínela ahora: cambiarla después no la cambia en una base de datos ya creada. |
| `ADMIN_USER`, `ADMIN_PASSWORD` | Tu primera cuenta, para entrar al portal. La contraseña necesita al menos 10 caracteres. |

Luego levanta todo:

```bash
docker compose --profile full up -d --build
curl http://localhost:8080/health
```

La primera compilación tarda un rato, porque el servicio de memoria descarga su modelo de embeddings. El último comando responde `cerebro gateway: ok` cuando el gateway está listo.

Abre `http://localhost:8080` e inicia sesión con la cuenta que definiste.

## La primera cuenta {#the-first-account}

La cuenta de `ADMIN_USER` y `ADMIN_PASSWORD` se llama usuario maestro. Vive solo en `.env`, no en la base de datos, y tiene el nivel `admin`. Para cambiar su contraseña, edita `.env` y vuelve a crear el servicio de autenticación:

```bash
docker compose --profile full up -d cerebro-auth-api
```

El token raíz no sirve para iniciar sesión: sin un usuario maestro, nadie puede entrar en una instancia nueva.

## Acceder desde otras máquinas {#reaching-it-from-other-machines}

El gateway solo escucha en `127.0.0.1`. Para usarlo desde otro lugar:

1. Pon delante del puerto 8080 un proxy inverso con HTTPS. Basta una regla que reenvíe todo.
2. Define `CEREBRO_PUBLIC_URL` en `.env` con la dirección pública, como `https://cerebro.example.com`, y vuelve a crear `cerebro-auth-api` y `cerebro-mcp`. Los asistentes que inician sesión desde el navegador la necesitan.

El puerto del gateway se cambia con `CEREBRO_GATEWAY_HOST_PORT`.

## Actualizar {#update}

```bash
git pull
docker compose --profile full up -d --build --remove-orphans
```

Las migraciones de la base de datos se ejecutan solas al arrancar cada servicio. Haz antes un respaldo: un administrador puede descargar una copia completa desde el portal o con `cerebro backup`.

Para un servidor, consulta [despliegue](/docs/server/deploy).
