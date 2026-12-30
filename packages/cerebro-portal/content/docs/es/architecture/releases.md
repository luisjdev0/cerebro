# Publicaciones y versiones {#releases}

## Versiones {#versions}

El repositorio tiene una sola versión, según [Semantic Versioning](https://semver.org/). `CHANGELOG.md` reúne los cambios bajo `Unreleased` hasta la siguiente. La `version` del `package.json` del portal debe coincidir con el encabezado más nuevo, y `version.test.ts` lo revisa. La pantalla de inicio de sesión y este sitio la muestran.

## Dependencias fijadas {#dependencies}

Cada imagen y el binario instalan sus dependencias de Python desde un `requirements.lock` con hashes, y CI desde `requirements-dev.lock`, así que se publica lo que se probó. Después de cambiar las dependencias de un `pyproject.toml`, ejecuta `python scripts/lock_python.py` (necesita `uv`); `--upgrade` mueve todas las versiones. Una prueba falla cuando a un lock le falta una dependencia declarada. El portal queda fijado por `pnpm-lock.yaml`.

## Cómo se publica una versión {#release}

```mermaid
flowchart TD
    pr["Pull request con pruebas en verde"] --> main["Fusión a main"]
    main --> new{"¿Encabezado de versión nuevo en CHANGELOG.md?"}
    new -->|"no"| stop["No se publica nada"]
    new -->|"sí"| wf["release-cli.yml"]
    wf --> bin["Binarios de PyInstaller para Linux y Windows"]
    bin --> gh["Release y etiqueta en GitHub"]
```

El flujo de trabajo también se puede iniciar con una etiqueta `v*` o a mano. Instala `cerebro-clients`, `cerebro-memory` y `cerebro-cli` y construye un archivo por sistema. Los publica con un archivo `SHA256SUMS` que los scripts de instalación comprueban. Sus acciones están fijadas a un commit, solo el trabajo que publica puede escribir y lo que entra en el binario está fijado por hash. El trabajo de la próxima versión mayor se acumula en su rama de versión antes de llegar a main.

## Instalaciones {#installations}

Una publicación entrega la línea de comandos; no actualiza ningún servidor. Cada instalación la actualiza quien la administra, y las migraciones se aplican al arrancar los servicios: mira [actualizaciones](/docs/server/updates). Los scripts de `gateway/install` descargan desde este repositorio; define `CEREBRO_REPO` para usar un fork.
