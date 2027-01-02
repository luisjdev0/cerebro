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
| `CEREBRO_HOOKS_HOST_PORT` | 8011 |

Desde fuera solo se debe llegar al gateway.

## Sesiones y ejecuciones {#sessions-and-runs}

| Variable | Significado | Valor por defecto |
|---|---|---|
| `SESSION_TTL_HOURS` | Duración de una sesión del portal | 12 |
| `MAX_FAILED_ATTEMPTS` | Contraseñas incorrectas de una cuenta desde una dirección antes de rechazar | 5 |
| `MAX_FAILED_ATTEMPTS_PER_ACCOUNT`, `MAX_FAILED_ATTEMPTS_PER_ADDRESS` | Lo mismo por cuenta desde cualquier lugar, y por dirección pública | 20 y 30 |
| `LOCKOUT_MINUTES` | Cuánto dura el rechazo | 15 |
| `FLOW_RUN_TTL_HOURS` | Tiempo sin actividad antes de que expire una ejecución | 72 |

## Programaciones {#hooks}

Las [programaciones](/docs/concepts/hooks) no necesitan nada para llamar webhooks. Las cabeceras secretas y los comandos necesitan cada uno su secreto.

| Variable | Significado | Valor por defecto |
|---|---|---|
| `HOOKS_SECRET_KEY` | Cifra las cabeceras secretas. Al menos 32 caracteres aleatorios | vacía: se rechazan las cabeceras secretas |
| `HOOKS_RUNNER_SECRET` | Lo comparten la API y el ejecutor de comandos. Al menos 32 caracteres aleatorios | vacía: el ejecutor no arranca |
| `HOOKS_RUNNER_MEMORY`, `HOOKS_RUNNER_CPUS` | Límites del ejecutor | `512m` y 1 |
| `HOOKS_RUNNER_NO_NEW_PRIVILEGES` | Ponla en `false` solo si el ejecutor no arranca con "operation not permitted", como pasa con Docker instalado como snap | `true` |
| `HOOKS_MAX_CONCURRENT` | Ejecuciones simultáneas, por proceso de la API | 10 |
| `HOOKS_KEEP_RUNS` | Ejecuciones que se guardan de cada programación | 50 |

Genera cada secreto con `openssl rand -hex 32`. Guarda `HOOKS_SECRET_KEY` en un lugar seguro: un respaldo de la base de datos no la incluye, y sin ella no se pueden leer los secretos guardados.

El ejecutor de comandos está apagado por defecto. Para encenderlo, define `HOOKS_RUNNER_SECRET` y agrega su perfil:

```bash
docker compose --profile full --profile hooks-runner up -d
```

Usa los mismos dos perfiles al actualizar, o el ejecutor se queda con la imagen anterior. Corre en una red propia, con la API como única vecina, y puede llegar a internet y a tu red local.

## Calendario {#calendar}

Los eventos propios del [calendario](/docs/concepts/calendar) no necesitan nada. Importar calendarios, los enlaces de suscripción y los [calendarios conectados](/docs/server/calendar-sync) necesitan una clave.

| Variable | Significado | Valor por defecto |
|---|---|---|
| `CALENDAR_SECRET_KEY` | Cifra las direcciones importadas, los enlaces y las credenciales de los calendarios conectados. Al menos 32 caracteres aleatorios | vacío: no se puede importar, crear enlaces ni conectar |
| `CEREBRO_PUBLIC_URL` | Con ella se construye el enlace completo y, si es `https`, los proveedores vuelven a ella | vacío: solo se muestra la ruta; al conectar hay que pegar una dirección |
| `CALENDAR_ALLOW_PRIVATE_URLS` | Permite importar calendarios y llegar a servidores CalDAV en redes privadas | `false` |
| `CALENDAR_MAX_BYTES`, `CALENDAR_MAX_EVENTS` | Límites de un archivo importado | 5000000 y 5000 |
| `CALENDAR_SYNC_MAX_EVENTS` | Eventos que se leen de un calendario conectado | 20000 |

Genera la clave con `openssl rand -hex 32` y guarda una copia: la copia de la base de datos no la incluye.

> Con `CALENDAR_ALLOW_PRIVATE_URLS=true`, cualquiera que pueda importar un calendario o conectar una cuenta CalDAV puede hacer que el servidor pida direcciones de tu red. Las direcciones de enlace local se rechazan siempre.

Si pones otro proxy delante, ten en cuenta que el secreto del enlace va en la ruta: no la registres.

## Páginas legales de tu instancia {#legal}

Escribe `about.md` y `privacy.md` en la carpeta `legal/` del despliegue (o en la carpeta que indique `CEREBRO_LEGAL_DIR`) y este sitio las muestra, sin iniciar sesión, en `/docs/legal/about` y `/docs/legal/privacy`. `about.es.md` y `privacy.es.md` agregan el texto en español. Una página sin su archivo no existe, y los cambios se ven al recargar. El servidor envía su texto en el HTML, así que se leen sin JavaScript. En `legal/` hay plantillas para empezar. Google pide ambas direcciones para publicar una app OAuth.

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
