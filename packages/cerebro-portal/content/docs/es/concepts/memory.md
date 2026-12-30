# Qué es una memoria {#what-a-memory-is}

Una afirmación corta y completa por sí sola que vale la pena conservar: un hecho, una preferencia, una decisión o un evento.

Una memoria tiene de una a tres frases que se entienden solas. No es una transcripción ni un documento. El asistente la escribe a partir de lo que dijiste, y convierte fechas relativas como "ayer" en fechas reales. Admite hasta 20,000 caracteres, y su título hasta 500.

## Qué contiene {#what-it-carries}

| Campo | Significado |
|---|---|
| Contenido | La afirmación |
| Título | Un nombre corto, tomado del contenido si no se indica |
| Contexto | El [contexto](/docs/concepts/contexts) al que pertenece. Cada memoria tiene exactamente uno |
| Tipo | Uno de [los cuatro tipos](/docs/concepts/memory-kinds) |
| Importancia | De 0 a 1; 0.5 si no se indica |
| Cuándo ocurrió | La fecha del evento, si la tiene |

## Cómo se encuentra {#how-it-is-found}

La búsqueda combina significado y palabras: se hace una búsqueda vectorial y otra de texto completo por separado, y se unen sus resultados ordenados. La pregunta no necesita usar las mismas palabras que la memoria.

## Cuando algo cambia {#when-something-changes}

Cambiar el contenido de una memoria no la sobrescribe. Se crea una nueva y la anterior queda marcada como reemplazada: el historial se conserva y las búsquedas dejan fuera la versión vieja. Cambiar solo el título, el tipo, la importancia o la fecha edita la misma memoria.

## Memorias de corto plazo {#short-term-memories}

Lo que solo importa un tiempo se puede guardar como de corto plazo: caduca en 7 días, tras los días que indiques o en una fecha y hora exactas. Una memoria caducada sale de las búsquedas, las listas, la línea de tiempo y las relaciones, pero no se borra: se puede buscar si lo pides y volverla permanente.

## Compactar un contexto {#compacting-a-context}

Un contexto que se ha hecho largo se puede compactar: se lo pides al asistente, él lee las memorias y escribe unos pocos resúmenes que las reemplazan, te muestra el antes y el después, y aplica el cambio solo cuando confirmas. No se borra nada: las memorias reemplazadas quedan como versiones anteriores, y una compactación se puede deshacer mientras sus resúmenes no se hayan tocado. Solo se compactan memorias que puedas cambiar.

## Olvidar {#forgetting}

Olvidar archiva la memoria, así que deja de aparecer en las búsquedas. El borrado permanente se pide aparte, para algo que nunca debió guardarse.

## Vínculos entre memorias {#links-between-memories}

Dos memorias se pueden vincular como `relates_to`, `caused_by`, `part_of`, `contradicts` o `follows`. Por ejemplo, una decisión puede apuntar al evento que la causó.

## Secretos {#secrets}

El contenido que parece una contraseña, una clave o un token se rechaza. Guarda una referencia como `secret://production/database` y deja el valor en otro lugar.
