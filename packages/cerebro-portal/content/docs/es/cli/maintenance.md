# Tamaño, respaldo y restauración {#size-backup-and-restore}

Comandos sobre toda la instancia.

## Tamaño {#size}

```bash
cerebro size
cerebro size --module docs --top 20
cerebro size --module memory --scope my-project
```

Dice cuántos caracteres ocupa el contenido. `--scope` es un contexto o categoría y requiere `--module`. `--top` es cuántos de los elementos más grandes listar, de 1 a 50.

## Respaldo {#backup}

```bash
cerebro backup [--output FOLDER]
```

Descarga de tu instancia una copia SQL completa de la base de datos, como administrador. Queda en `~/cerebro-backups/` si no indicas otra carpeta, y solo tú puedes leerla.

## Restaurar {#restore}

```bash
cerebro restore <file.sql> [--yes]
```

Ejecuta el archivo contra la base de datos de una instalación con Docker Compose. Hay que ejecutarlo en el servidor, desde una copia del repositorio instalada desde el código fuente; el binario descargado no puede hacerlo.

> Restaura en una base de datos vacía. Consulta antes los [respaldos](/docs/server/backups#restore).
