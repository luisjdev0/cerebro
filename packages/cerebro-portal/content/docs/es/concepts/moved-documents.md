# Documentos movidos {#moved-documents}

Cambiar el slug o la categoría de un documento no rompe su dirección anterior.

## Qué pasa {#what-happens}

Cuando un documento se mueve, o se renombra su categoría, se recuerda la dirección anterior. Al leerla se devuelve el documento desde donde está ahora, y se avisa.

El asistente recibe un aviso como este:

```
NOTICE: the path 'guides/deploy' you asked for no longer exists -- this document was moved to 'ops/deploy-runbook'.
```

Se le pide que use la dirección nueva a partir de entonces, y que corrija la vieja donde la tuviera guardada, en una memoria o en otro documento.

## Cuando se reutiliza la dirección anterior {#when-the-old-address-is-reused}

Un documento real siempre gana a una redirección. Si un documento nuevo ocupa la dirección anterior, al leerla se devuelve el nuevo.

## Qué tienes que hacer {#what-you-need-to-do}

Nada, salvo usar la dirección nueva.
