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

## La dirección pública {#the-public-address}

Defínela en `.env` y vuelve a crear los dos servicios que la anuncian:

```bash
CEREBRO_PUBLIC_URL=https://cerebro.example.com
```

```bash
docker compose --profile full up -d cerebro-auth-api cerebro-mcp
```

Sin ella la dirección se toma de lo que reenvía tu proxy, que el gateway acepta de un proxy en una dirección privada o local. Defínela de todos modos: no depende de cabeceras.

Los asistentes que [inician sesión desde el cliente](/docs/agents/connect#sign-in-from-the-client) necesitan un certificado en el que confíen y deben poder llegar a `/mcp`, `/.well-known/` y `/api/auth/oauth/`.

## Comprobarlo {#check-it}

```bash
curl https://cerebro.example.com/health
curl https://cerebro.example.com/api/memory/health
```

## Sin dominio {#without-a-domain}

Una red privada, como una VPN, mantiene la instancia fuera de internet. Pon en `CEREBRO_GATEWAY_BIND` la dirección del servidor en esa red. Los asistentes alojados no pueden llegar ahí.
