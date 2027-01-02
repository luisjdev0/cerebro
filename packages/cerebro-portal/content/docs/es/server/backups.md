# Respaldos y restauración {#backups-and-restore}

Una sola base de datos PostgreSQL guarda todo el contenido, así que un volcado cubre memoria, documentos, flujos, el planner, las programaciones con sus scripts y los accesos. Redis solo guarda la posición actual de las ejecuciones en curso.

> Las cabeceras secretas de las programaciones se guardan cifradas con `HOOKS_SECRET_KEY`, que está en `.env` y no en el volcado. Guarda también una copia.
>
> Lo mismo vale para `CALENDAR_SECRET_KEY`: cifra las direcciones de los calendarios importados, los enlaces de suscripción y las credenciales de los calendarios conectados.

> Un volcado contiene todo, incluidos los hashes de contraseñas y tokens. Guárdalo cifrado o en un lugar privado, y conserva una copia fuera del servidor.

## Descargar una copia {#download-a-copy}

Desde cualquier máquina, como administrador:

```bash
cerebro backup
```

O usa **Administración › Respaldo** en el portal.

## Programarlo en el servidor {#schedule-one-on-the-server}

Un volcado diario a las 03:15 que conserva 14 días, agregado con `crontab -e`:

```
15 3 * * * cd ~/cerebro && mkdir -p backups && docker compose exec -T postgres pg_dump -U knowledgeos knowledgeos | gzip > backups/cerebro-$(date +\%Y\%m\%d).sql.gz && find backups -name '*.sql.gz' -mtime +14 -delete
```

La base de datos y su usuario se llaman `knowledgeos`.

## Restaurar {#restore}

Un volcado se restaura en una base de datos **vacía**. Sobre una que ya tiene los datos, las sentencias fallan una por una y el resultado no queda como la copia.

Prueba tus respaldos de vez en cuando en una base aparte:

```bash
docker compose exec -T postgres createdb -U knowledgeos cerebro_restore_test
gunzip -c backups/cerebro-YYYYMMDD.sql.gz | docker compose exec -T postgres psql -U knowledgeos -d cerebro_restore_test
```

Para recuperar una instancia, detén los servicios que usan la base de datos, créala de nuevo vacía y carga el volcado:

```bash
docker compose --profile full stop
docker compose up -d postgres
docker compose exec -T postgres dropdb -U knowledgeos knowledgeos
docker compose exec -T postgres createdb -U knowledgeos knowledgeos
docker compose exec -T postgres psql -U knowledgeos -d knowledgeos -v ON_ERROR_STOP=1 < cerebro-backup.sql
docker compose --profile full up -d
```

> `dropdb` destruye los datos actuales. Haz antes una copia.

`cerebro restore` solo ejecuta el paso de carga, en una sola transacción: si una sentencia falla, se detiene, lo informa y no cambia nada.
