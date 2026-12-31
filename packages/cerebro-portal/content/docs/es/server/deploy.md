# Despliegue {#deployment}

Instala cerebro en un servidor con Docker Compose. Para una prueba rápida en tu propia máquina, basta [instalar y ejecutar](/docs/getting-started/install).

## Requisitos {#requirements}

- Un servidor Linux con Docker Engine 25 o posterior y el plugin Compose, y Git.
- Memoria para PostgreSQL, Redis y los servicios; el servicio de memoria carga un modelo de embeddings.
- Un nombre de dominio, si los asistentes o las personas van a llegar por internet.

En el firewall abre solo SSH y los puertos de HTTPS. La base de datos, Redis, las API y el gateway escuchan en `127.0.0.1`.

## Instalar {#install}

```bash
git clone https://github.com/luisjdev0/cerebro.git
cd cerebro
cp .env.example .env
chmod 600 .env
```

Define los secretos antes del primer arranque:

```bash
sed -i "s/^API_TOKEN=.*/API_TOKEN=$(openssl rand -hex 32)/" .env
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" .env
```

Después escribe `ADMIN_USER` y `ADMIN_PASSWORD` en `.env`, y `CEREBRO_PUBLIC_URL` si tienes un dominio. Consulta la [configuración](/docs/server/configuration).

```bash
docker compose --profile full up -d --build
docker compose ps
curl http://localhost:8080/health
```

La primera compilación tarda algunos minutos porque descarga el modelo. Sin `--profile full`, Compose levanta solo PostgreSQL y Redis, lo que sirve para desarrollar.

## La primera cuenta {#the-first-account}

`ADMIN_USER` y `ADMIN_PASSWORD` definen el usuario maestro: un administrador que vive solo en `.env`. La contraseña necesita al menos 10 caracteres. El token raíz no sirve para iniciar sesión, así que sin este usuario nadie puede entrar en una instancia nueva.

Para cambiar la contraseña, edita `.env` y vuelve a crear el servicio:

```bash
docker compose --profile full up -d cerebro-auth-api
```

## Qué sigue {#next}

1. [Pon HTTPS delante](/docs/server/https).
2. [Programa respaldos](/docs/server/backups).
3. Repasa la [lista de seguridad](/docs/server/security#checklist).
