# HTTPS y proxy inverso {#https-and-reverse-proxy}

El gateway sirve todo en un solo puerto de `127.0.0.1`. Para llegar desde fuera, pon delante un proxy con HTTPS.

## Con Caddy {#with-caddy}

Basta un bloque, y Caddy obtiene el certificado solo:

```
cerebro.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

## Con nginx {#with-nginx}

```nginx
server {
    listen 443 ssl;
    server_name cerebro.example.com;
    # ssl_certificate and ssl_certificate_key

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_buffering off;
        proxy_read_timeout 1800s;
    }
}
```

El tiempo de espera largo permite descargar un respaldo grande.

## Direcciones de los clientes {#client-addresses}

Los inicios de sesión fallidos se limitan por dirección del cliente, así que conviene que el servidor la conozca. El gateway no cree en una cabecera `X-Forwarded-For` salvo que se le indique: detrás de tu proxy todos los clientes parecen el proxy, y cualquiera puede bloquear una cuenta para todos durante 15 minutos. Con el proxy en el mismo equipo y el gateway en `127.0.0.1`, define esto en `.env` y vuelve a crear el gateway:

```bash
CEREBRO_TRUSTED_PROXIES=private_ranges
```

El proxy debe escribir la cabecera él mismo. Caddy lo hace; en nginx agrega `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`. No lo definas si otros pueden llegar al gateway desde una red privada, porque podrían declarar cualquier dirección.

Si tu proxy llega al gateway desde una dirección pública (otro servidor, una CDN), pon ahí sus direcciones: si no, el límite de 30 inicios fallidos por dirección cubre a todos tus usuarios a la vez.

El gateway además limita el cuerpo de las peticiones a 16 MB (64 KB para `/api/auth`); permite al menos lo mismo en tu proxy (nginx: `client_max_body_size 16m;`).

## La dirección pública {#the-public-address}

Defínela en `.env` y vuelve a crear los dos servicios que la anuncian:

```bash
CEREBRO_PUBLIC_URL=https://cerebro.example.com
```

```bash
docker compose --profile full up -d cerebro-auth-api cerebro-mcp
```

Sin ella la dirección se toma de la petición: el `Host` que conserva tu proxy y el esquema que reenvía. Defínela de todos modos: no depende de cabeceras.

Los asistentes que [inician sesión desde el cliente](/docs/agents/connect#sign-in-from-the-client) necesitan un certificado en el que confíen y deben poder llegar a `/mcp`, `/.well-known/` y `/api/auth/oauth/`.

## Comprobarlo {#check-it}

```bash
curl https://cerebro.example.com/health
curl https://cerebro.example.com/api/memory/health
```

## Sin dominio {#without-a-domain}

Una red privada, como una VPN, mantiene la instancia fuera de internet. Pon en `CEREBRO_GATEWAY_BIND` la dirección del servidor en esa red. Los asistentes alojados no pueden llegar ahí.
