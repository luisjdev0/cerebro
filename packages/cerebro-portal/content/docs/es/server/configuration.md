# Configuración {#configuration}

Todo se define con variables de entorno en `.env`, junto a `compose.yaml`. `.env.example` las explica. Después de cambiar una, ejecuta `docker compose --profile full up -d`.

## Secretos y acceso {#secrets-and-access}

| Variable | Significado | Valor por defecto |
|---|---|---|
| `API_TOKEN` | Token raíz: acceso total. Obligatorio, mínimo 16 caracteres | ninguno: los servicios no arrancan sin él |
| `POSTGRES_PASSWORD` | Contraseña de la base de datos | obligatoria |
| `ADMIN_USER`, `ADMIN_PASSWORD` | Usuario maestro, con contraseña de 10 caracteres o más | vacías, desactivado |
| `CEREBRO_PUBLIC_URL` | Dirección pública, sin barra final | se toma de la petición |
| `OAUTH_REDIRECT_ALLOWLIST` | Direcciones de los proveedores que pueden conectarse (esquema, host y ruta), separadas por comas | cualquiera |
| `CEREBRO_TRUSTED_PROXIES` | Proxies cuya dirección de cliente reenviada conserva el gateway, como `private_ranges` | ninguno |

## Puertos {#ports}

| Variable | Valor por defecto |
|---|---|
| `CEREBRO_GATEWAY_HOST_PORT` | 8080 |
| `CEREBRO_GATEWAY_BIND` | 127.0.0.1 |
| `POSTGRES_HOST_PORT` | 5432 |
| `REDIS_HOST_PORT` | 6379 |
| `CEREBRO_MEMORY_HOST_PORT` | 8005 |
| `CEREBRO_DOCS_HOST_PORT` | 8006 |
| `CEREBRO_FLOWS_HOST_PORT` | 8007 |
| `CEREBRO_AUTH_HOST_PORT` | 8008 |
| `CEREBRO_PLANNER_HOST_PORT` | 8009 |

Desde fuera solo se debe llegar al gateway.

## Sesiones y ejecuciones {#sessions-and-runs}

| Variable | Significado | Valor por defecto |
|---|---|---|
| `SESSION_TTL_HOURS` | Duración de una sesión del portal | 12 |
| `MAX_FAILED_ATTEMPTS` | Contraseñas incorrectas de una cuenta desde una dirección antes de rechazar | 5 |
| `MAX_FAILED_ATTEMPTS_PER_ACCOUNT`, `MAX_FAILED_ATTEMPTS_PER_ADDRESS` | Lo mismo por cuenta desde cualquier lugar, y por dirección pública | 20 y 30 |
| `LOCKOUT_MINUTES` | Cuánto dura el rechazo | 15 |
| `FLOW_RUN_TTL_HOURS` | Tiempo sin actividad antes de que expire una ejecución | 72 |

## Embeddings {#embeddings}

| Variable | Valor por defecto |
|---|---|
| `EMBEDDING_MODEL` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` |
| `EMBEDDING_DIMENSION` | 384 |

> Elige el modelo antes de guardar memorias. La dimensión queda fija en la base de datos, así que cambiarla después implica recalcular todas las memorias. El modelo se incluye al compilar la imagen.

## Motor de contexto {#context-engine}

Ajustan cómo una búsqueda sin contexto [elige uno](/docs/concepts/contexts#searching-without-naming-a-context). Los valores por defecto están calibrados; cámbialos solo para experimentar.

| Variable | Valor por defecto |
|---|---|
| `CONTEXT_ENGINE_CANDIDATE_POOL` | 20 |
| `CONTEXT_ENGINE_DOMINANCE_THRESHOLD` | 0.45 |
| `CONTEXT_ENGINE_MARGIN_THRESHOLD` | 0.25 |
| `CONTEXT_ENGINE_PREFERENCE_BOOST_PER_WEIGHT` | 0.008 |
| `CONTEXT_ENGINE_MENTION_BOOST` | 0.12 |
| `CONTEXT_ENGINE_CANDIDATES_MIN`, `CONTEXT_ENGINE_CANDIDATES_MAX` | 2 y 4 |
| `CONTEXT_ENGINE_RESULTS_PER_CANDIDATE` | 3 |

`CONTEXT_ENGINE_RESOLVER=ollama`, con `OLLAMA_URL` y `OLLAMA_MODEL`, agrega un modelo local opcional para decidir los casos ambiguos. Está desactivado (`none`) por defecto.

## Conexiones {#connections}

`DATABASE_URL`, `REDIS_URL`, `APP_HOST` y `APP_PORT` solo importan cuando ejecutas un servicio fuera de Docker. Compose las define dentro de su red.
