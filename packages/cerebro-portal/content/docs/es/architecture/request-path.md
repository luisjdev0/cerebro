# El recorrido de una petición {#the-path-of-a-request}

Lo que ocurre entre un cliente y la base de datos.

## A través del gateway {#gateway}

```diagram
Cliente :: GET /api/docs/documents; Authorization: Bearer token
↓
Tu proxy :: TLS; opcional, fuera de cerebro
↓
Gateway :: Quita /api/docs; elige el servicio
↓
cerebro-docs :: 1. Quién es; 401 | 2. Si puede hacerlo; 403 | 3. Qué contenido; consulta filtrada
↓
PostgreSQL :: cerebro_docs; datos | cerebro_auth; identidad, solo lectura
```

1. El servicio toma el token del encabezado. Si no es el token raíz, busca su hash en `cerebro_auth` y lo rechaza si es desconocido, está revocado, desactivado o vencido.
2. Revisa el alcance del token (`read` o `write`), su acceso al módulo y, cuando corresponde, al contexto o categoría pedidos.
3. Agrega la condición de propiedad a la propia consulta, así que el contenido que no puedes ver nunca llega a una lista. Un documento de otra persona responde igual que uno que no existe.

## A través de MCP {#mcp}

```diagram
Conector :: MCP sobre HTTP; POST /mcp
↓
Gateway :: reenvía /mcp
↓
cerebro-mcp :: Revisa el token; sin estado | Herramienta; llama a cerebro-clients
↓ el mismo token
Servicio :: las mismas tres revisiones
```

El servidor MCP del gateway no tiene token propio: reenvía el de cada petición, así que quien llama puede hacer exactamente lo que ese token permite. El servidor local (stdio) usa el token de tu entorno o el de tu inicio de sesión guardado, y pasa por el gateway como cualquier otro cliente.
