# El skill {#the-skill}

Conectar le da al asistente las herramientas. El skill le enseña cuándo y cómo usarlas.

## Qué dice {#what-it-says}

- Buscar en cerebro antes de decir que no sabe algo de ti, y nunca inventar memorias, documentos ni pasos de un flujo.
- Al empezar una conversación, buscar el contexto que necesita.
- Elegir entre memoria, documento y flujo.
- Informar los errores tal como son, y distinguir lo que encontró, lo que no está guardado y lo que no pudo consultar.
- Administrar usuarios y tokens solo cuando tú lo pidas.

## Dónde está {#where-it-is}

En el repositorio, en `skills/cerebro/`: el archivo `SKILL.md` y una referencia por módulo en `references/`.

## Instalarlo {#install-it}

El skill es una carpeta, no parte del servidor, así que lo agregas a cada asistente tú mismo.

- **Claude Code**: copia `skills/cerebro` en tu carpeta de skills, como `~/.claude/skills/`.
- **claude.ai**: comprime la carpeta en un archivo ZIP y súbelo en la configuración de skills.
- **Otros clientes**: pega el contenido de `SKILL.md` en las instrucciones del asistente.

Una copia subida no se actualiza sola. Vuelve a subirla después de actualizar cerebro, si el skill cambió.
