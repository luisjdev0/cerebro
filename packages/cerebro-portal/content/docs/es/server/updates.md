# Actualizaciones {#updates}

Actualiza un servidor trayendo el código nuevo y compilándolo otra vez.

## Pasos {#steps}

1. [Haz un respaldo](/docs/server/backups).
2. Lee en [Novedades](/docs/server/changelog) los cambios de las versiones que te saltas.
3. Actualiza:

```bash
cd cerebro
git pull
docker compose --profile full build
docker compose --profile full up -d --remove-orphans
```

4. Comprueba que todos los servicios estén sanos:

```bash
docker compose ps
curl http://localhost:8080/health
```

Las migraciones de la base de datos se ejecutan solas al arrancar cada servicio. `--remove-orphans` elimina los contenedores de servicios renombrados o quitados; los datos viven en volúmenes y no se tocan.

## Clientes {#clients}

El [binario](/docs/cli/install#install-the-binary) se actualiza ejecutando de nuevo el script de instalación. Si [el skill](/docs/agents/skill) cambió, vuelve a subirlo a tus asistentes.
