# Qué ve cada rol {#what-each-role-sees}

En cada petición se responden dos preguntas: qué partes puedes abrir y de quién es el contenido que ves en ellas.

## Los tres niveles {#the-three-levels}

| Nivel | Módulos, contextos y categorías | Contenido de quién |
|---|---|---|
| `user` | Lo que indica el propio token | Solo el suyo |
| `owner` | Lo que conceden sus grupos, con la posibilidad de que el token lo acote | El suyo y el de todos los que comparten un grupo con él |
| `admin` | Todo, salvo que el token nombre solo algunos módulos | El de todos |

Un token puede acotar lo que conceden los grupos de un usuario, nunca ampliarlo. Un `owner` sin grupo, y sin acceso de otra fuente, no puede abrir nada.

## Contraseñas y el nivel `user` {#passwords-and-the-user-level}

Una sesión con contraseña no nombra módulos propios. Para las personas que entran con contraseña, usa el nivel `owner` y ponlas en un grupo, o `admin` para los administradores.

## Contenido y contenedores {#content-and-containers}

Las memorias, los documentos y los flujos pertenecen a quien los creó, y a ellos se aplica la tabla de arriba. El contenido creado con el token raíz o por el usuario maestro no tiene dueño, así que solo lo ven los administradores.

Los contextos y las categorías son distintos: los comparten todos los que tienen permiso para usarlos. Solo quien los creó o un administrador puede editarlos.

## Lo que solo hacen los administradores {#what-only-administrators-do}

- Administrar usuarios, grupos y tokens.
- Eliminar contextos y categorías.
- Leer los logs y descargar un respaldo.

Un token de servicio que no pertenece a ningún usuario no tiene contenido "propio" al que limitarse: dale solo los módulos, contextos y categorías que necesita.
