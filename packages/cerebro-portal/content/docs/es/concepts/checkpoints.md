# Puntos de control {#checkpoints}

Un punto de control detiene una ejecución hasta que el paso se aprueba o se rechaza.

## Cómo es {#what-it-looks-like}

```yaml
- id: publish
  type: task
  description: Publish the release notes.
  next: done
  checkpoint:
    prompt: Have the release notes been reviewed?
    on_reject: draft
```

El paso se entrega, y el servidor se niega a dar el siguiente mientras su punto de control siga abierto.

## Aprobar y rechazar {#approving-and-rejecting}

- **Aprobar**: la siguiente petición avanza como indica el paso.
- **Rechazar**, con un motivo: la ejecución salta de inmediato al paso indicado en `on_reject`. El motivo queda en el historial de la ejecución.

Rechazar no aborta la ejecución. Normalmente lleva a un paso anterior, aunque quien escribe el flujo puede apuntarlo a un paso terminal para terminar ahí.

## Quién aprueba {#who-approves}

La aprobación y el rechazo los envía el asistente a través de MCP. El servidor hace cumplir la parada, pero no puede saber si se le preguntó a una persona. Al asistente se le indica que confirme contigo antes de aprobar algo de lo que no esté seguro; si importa, escribe en la pregunta del punto de control que una persona tiene que estar de acuerdo.

## Puntos de control opcionales {#optional-checkpoints}

Con `required: false` el punto de control no detiene la ejecución.
