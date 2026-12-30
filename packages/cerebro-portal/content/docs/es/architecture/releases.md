# Versiones y publicaciones {#releases-and-versions}

## Versiones {#versions}

Todo el repositorio tiene una sola versión, según el [versionado semántico](https://semver.org/lang/es/). `CHANGELOG.md` reúne lo que cambió bajo `Unreleased` hasta la siguiente versión. La versión del portal, en su `package.json`, debe ser la misma, y una prueba lo comprueba.

## Cómo se publica una versión {#release}

```diagram
Pull request :: Pruebas en verde
↓ se integra en main
CHANGELOG.md :: Un encabezado de versión nuevo
↓ GitHub Actions
Publicación :: Etiqueta | Línea de comandos para Linux y Windows
```

## Instalaciones {#installations}

Publicar una versión no actualiza ningún servidor: cada instalación la actualiza quien la opera. Mira las [actualizaciones](/docs/server/updates). Los scripts de instalación descargan la línea de comandos de las publicaciones de este repositorio; define `CEREBRO_REPO` para usar las de tu fork.
