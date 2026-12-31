# Usuarios, grupos y tokens {#users-groups-and-tokens}

Quién llama, qué puede abrir y el secreto que lo demuestra.

## Usuarios {#users}

Un usuario tiene un nombre, un nivel (`user`, `owner` o `admin`) y, opcionalmente, una contraseña. Los usuarios se desactivan, no se eliminan; desactivar uno detiene todos sus tokens.

## Grupos {#groups}

Un grupo reúne usuarios e indica qué pueden alcanzar: qué módulos (memoria, documentos, flujos, planner, programaciones, calendario) y, si se quiere, solo algunos contextos, categorías o proyectos (nunca calendarios, que son personales). Los grupos dan acceso a los usuarios de nivel `owner`. Para los usuarios de nivel `user`, los contextos, categorías y proyectos que un grupo nombra uno por uno pasan a ser legibles; consulta los [roles](/docs/concepts/roles#what-a-group-gives-the-user-level).

## Tokens {#tokens}

Cada petición lleva un token. Un token pertenece a un usuario, o es independiente para un servicio, y entonces indica su propio nivel y sus módulos. Tiene permiso `read`, o `read` y `write`. Su secreto se muestra solo al crearlo.

Un token se puede apagar y encender en el portal, o revocar para siempre.

## Sesiones {#sessions}

Iniciar sesión con contraseña crea un token de sesión.

| Dónde | Cuánto dura |
|---|---|
| Portal | 12 horas por defecto |
| Línea de comandos | Hasta que cierras sesión o se revoca |
| Asistente conectado iniciando sesión | Se renueva solo hasta que se revoca |

Cambiar una contraseña cierra todas las sesiones de ese usuario. Tras cinco contraseñas incorrectas la cuenta se bloquea durante 15 minutos.

## El token raíz y el usuario maestro {#the-root-token-and-the-master-user}

El token raíz es el `API_TOKEN` del servidor: acceso total, para la puesta en marcha y las emergencias. El usuario maestro es la cuenta de administrador definida en el `.env` del servidor. Ninguno de los dos es un registro en la base de datos.

## Crearlos {#creating-them}

En el portal, en **Administración**, o con la línea de comandos como administrador:

```bash
cerebro user create ana --access-level owner --password
cerebro group create team
cerebro group set-scopes team --modules memory,docs,flows,planner
cerebro group add-member team ana
cerebro token create ana-agent --scopes read,write --user ana
```

Consulta [qué ve cada rol](/docs/concepts/roles).
