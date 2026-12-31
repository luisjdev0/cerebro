# Qué es cerebro {#what-is-cerebro}

Servicios autoalojados que le dan a un modelo de IA memoria, documentos, flujos de trabajo paso a paso y un planner de proyectos que duran más que una conversación.

El modelo los usa a través de [MCP](https://modelcontextprotocol.io). Las personas usan un portal web y una herramienta de línea de comandos. Tú ejecutas tu propia instancia: clonas el repositorio, la levantas y, si quieres, la modificas. El código está [en GitHub](https://github.com/luisjdev0/cerebro) con licencia MIT.

## Tres tipos de contenido {#three-kinds-of-content}

Se mantienen separados a propósito, para que cada uno haga bien su trabajo.

| | Memoria | Documentos | Flujos |
|---|---|---|---|
| Guarda | Hechos, preferencias, decisiones y eventos cortos y destilados | Markdown completo, nunca resumido | Procedimientos con decisiones y puntos de control que se aprueban |
| Suele escribirlo | El asistente, a partir de lo que le cuentas | Tú, o el asistente con el texto completo | Tú, o el asistente, en YAML |
| Se lee | Buscando, para recordar lo que importa ahora | Cuando hace falta el texto exacto | Un paso a la vez, mientras se hace el trabajo |

## ¿Cuál necesito? {#which-one-do-i-want}

- "Recuerda que prefiero respuestas cortas" o "Elegimos PostgreSQL por su búsqueda de texto completo" es una [memoria](/docs/concepts/memory).
- Una guía de despliegue, un acta de reunión o una especificación, donde las palabras importan, es un [documento](/docs/concepts/documents).
- Una respuesta a incidentes o una lista de incorporación, con un orden de pasos, es un [flujo](/docs/concepts/how-a-flow-runs).
- Un trabajo que se sigue durante semanas, con sus etapas y lo que falta, es un [proyecto del planner](/docs/concepts/planner).
- Algo que el servidor debe hacer a una hora fija, como llamar a un webhook o ejecutar un script, es una [programación](/docs/concepts/hooks), que gestionan los administradores.
- Una cita, o ver juntas las fechas de tu trabajo y tus otros calendarios, es cosa del [calendario](/docs/concepts/calendar).

Una memoria puede apuntar a un documento en lugar de copiarlo, con una dirección como `cerebro-docs://category/slug`.

## Lo que no es {#what-it-is-not}

- No es un modelo ni una aplicación de chat. Tú traes tu propio asistente.
- No es un servicio alojado. Nada funciona si no lo despliegas.
- No graba tus conversaciones. Más adelante solo está lo que se guardó de forma explícita.
- No es un gestor de secretos. La memoria rechaza contenido que parezca una contraseña o una clave; guarda en su lugar una referencia como `secret://production/database`. Los documentos no se filtran, así que no pongas secretos en ellos.

## Cómo encajan las piezas {#how-the-pieces-fit}

```
asistente / CLI / navegador
          |
       gateway            un solo puerto
          |-- /api/memory  /api/docs  /api/flows  /api/planner  /api/hooks  /api/calendar  /api/auth
          |-- /mcp         herramientas para asistentes
          |-- /docs/api    referencia interactiva de la API
          |-- /docs        esta documentación
          `-- /            portal web
```

Todos los servicios comparten una base de datos PostgreSQL, cada uno con su propio esquema. Los flujos usan además Redis para recordar por dónde va cada ejecución. Los [usuarios, grupos y tokens](/docs/concepts/users-groups-tokens) deciden quién puede ver qué.
