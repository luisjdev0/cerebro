# Qué ve cada rol {#what-each-role-sees}

En cada petición se responden dos preguntas: qué partes puedes abrir y de quién es el contenido que ves en ellas.

## Los tres niveles {#the-three-levels}

| Nivel | Módulos, contextos, categorías y proyectos | Contenido de quién |
|---|---|---|
| `user` | Lo que indica el propio token; todos los módulos si no nombra ninguno | El suyo, más la lectura de lo que nombren sus grupos |
| `owner` | Lo que conceden sus grupos, con la posibilidad de que el token lo acote | El suyo y el de todos los que comparten un grupo con él |
| `admin` | Todo, siempre: el token de un administrador no se puede acotar | El de todos |

Un token puede acotar lo que conceden los grupos de un usuario, nunca ampliarlo. Un `owner` sin grupo, y sin acceso de otra fuente, no puede abrir nada. La restricción del token se aplica también cuando el grupo concede un módulo entero.

## Contraseñas y el nivel `user` {#passwords-and-the-user-level}

Una sesión con contraseña no nombra módulos propios. Por eso una persona con nivel `user` abre memoria, documentos, flujos, planner y [calendario](/docs/concepts/calendar), y trabaja en ellos con lo que ha creado. Las [programaciones](/docs/concepts/hooks) quedan aparte: solo las tienen los administradores. Sin ningún grupo no ve nada de los demás.

## Qué da un grupo al nivel `user` {#what-a-group-gives-the-user-level}

Cuando uno de sus grupos nombra una por una categorías (documentos, flujos), proyectos (planner), calendarios o contextos (memoria), un `user` puede además leer todo lo que hay en ellos, lo haya creado quien sea: abrir, listar, buscar, versiones, diagramas, ejecuciones y conteos.

- Un grupo que concede un módulo entero sin nombrar ninguno no abre nada de los demás.
- Es solo lectura. Para editar, eliminar, archivar, ejecutar un flujo y actuar sobre una ejecución, el contenido tiene que ser suyo.
- Puede añadir contenido propio a esas categorías y contextos.
- En un documento de otra persona solo se muestran las versiones guardadas en una categoría nombrada.
- Un token acotado a ciertos módulos, contextos o categorías no gana nada fuera de ellos.
- Al sacar al usuario del grupo pierde el acceso de inmediato.

## Espacios de proyecto {#project-spaces}

Un proyecto del planner [es dueño de un contexto de memoria y una categoría de documentos](/docs/concepts/planner). Dentro de ellos, y solo ahí, quien puede usar el proyecto tiene acceso completo: leer, agregar, editar, archivar y eliminar, incluido lo que escribieron otras personas, sin que se le conceda el contexto o la categoría. Es una excepción deliberada a las reglas anteriores.

Quién puede usar el proyecto: su creador, los administradores, los miembros de un grupo que nombra el proyecto (y tiene el módulo planner) y los miembros de nivel `owner` de un grupo en el que está el creador.

La excepción no da nada más:

- El token sigue necesitando el módulo de memoria o de documentos, y `write` para cambiar algo.
- Un token acotado a ciertos módulos, proyectos, contextos o categorías no gana nada fuera de ellos. Uno que no puede usar el planner no recibe acceso por proyecto.
- Cualquier miembro puede editar un documento, pero solo su dueño puede moverlo a otra categoría.
- Al salir del grupo se pierde el acceso de inmediato.
- Un contexto o categoría que el proyecto solo enlaza no forma parte de él.

## Contenido y contenedores {#content-and-containers}

Las memorias, los documentos, los flujos y las tareas pertenecen a quien los creó, y a ellos se aplica la tabla de arriba. El contenido creado con el token raíz o por el usuario maestro no tiene dueño, así que solo lo ven los administradores.

Los contextos, las categorías y los proyectos son distintos: los comparten todos los que tienen permiso para usarlos. Solo quien los creó o un administrador puede editarlos; los miembros de un proyecto también pueden editar el nombre y la descripción del contexto y la categoría que le pertenecen.

A una persona de nivel `user` solo se le muestran, en las listas y como candidatos de búsqueda, los contextos y categorías que creó, en los que tiene contenido o que un grupo suyo nombra uno por uno, ocultos incluidos. Usar uno por su slug exacto funciona como para cualquiera. Un slug que un grupo nombra solo puede dárselo un administrador a un contexto o categoría nuevos o renombrados, y a un grupo solo se le pueden dar nombres que existan.

## Lo que solo hacen los administradores {#what-only-administrators-do}

- Administrar usuarios, grupos y tokens.
- Eliminar contextos y categorías. Un proyecto lo elimina su creador o un administrador, y se lleva el contexto y la categoría que le pertenecen, aunque el creador no sea administrador.
- Leer los logs y descargar un respaldo.

Un token de servicio que no pertenece a ningún usuario es `owner` o `admin`; para limitar lo que puede hacer un asistente, dale un token de una cuenta `user` u `owner`.
