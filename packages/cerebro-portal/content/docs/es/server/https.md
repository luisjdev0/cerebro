# HTTPS y proxy inverso {#https-and-reverse-proxy}

El gateway sirve todo en un solo puerto de `127.0.0.1`. Para llegar desde fuera, pon delante un proxy con HTTPS.

## Qué debe hacer el proxy {#what-the-proxy-must-do}

Los ejemplos suponen que el proxy corre en el mismo equipo que cerebro y que el gateway escucha en el puerto 8080 (`CEREBRO_GATEWAY_HOST_PORT`). Con cualquier proxy:

- Envía el sitio completo a ese puerto, sin prefijo de ruta.
- Conserva la cabecera `Host` y envía `X-Forwarded-Proto: https` y `X-Forwarded-For`.
- Permite cuerpos de petición de 16 MB.
- No almacenes las respuestas en búfer: `/mcp` las envía por partes.
- Espera lo suficiente para descargar un respaldo grande.

## Con Caddy {#with-caddy}

Basta un bloque. Caddy obtiene el certificado solo y ya cumple todo lo anterior:

```
cerebro.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

## Con nginx {#with-nginx}

nginx solo admite 1 MB por defecto y no envía la dirección del cliente si no se le pide:

```nginx
server {
    listen 443 ssl;
    server_name cerebro.example.com;
    ssl_certificate     /etc/ssl/cerebro.example.com/fullchain.pem;
    ssl_certificate_key /etc/ssl/cerebro.example.com/privkey.pem;

    client_max_body_size 16m;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_buffering off;
        proxy_read_timeout 1800s;
    }
}
```

## Con Apache {#with-apache}

Primero habilita los módulos (Debian y Ubuntu):

```bash
sudo a2enmod ssl proxy proxy_http headers
sudo systemctl restart apache2
```

Apache añade `X-Forwarded-For` por sí mismo:

```apache
<VirtualHost *:443>
    ServerName cerebro.example.com

    SSLEngine on
    SSLCertificateFile    /etc/ssl/cerebro.example.com/fullchain.pem
    SSLCertificateKeyFile /etc/ssl/cerebro.example.com/privkey.pem

    ProxyPreserveHost On
    RequestHeader set X-Forwarded-Proto "https"
    LimitRequestBody 16777216
    ProxyTimeout 1800

    ProxyPass        / http://127.0.0.1:8080/ flushpackets=on
    ProxyPassReverse / http://127.0.0.1:8080/
</VirtualHost>
```

Cambia las rutas de los certificados por las tuyas.

## Direcciones de los clientes {#client-addresses}

Los inicios de sesión fallidos se limitan por dirección del cliente, así que conviene que el servidor la conozca. El gateway no cree en una cabecera `X-Forwarded-For` salvo que se le indique: detrás de tu proxy todos los clientes parecen el proxy, y cualquiera puede bloquear una cuenta para todos durante 15 minutos. Con el proxy en el mismo equipo y el gateway en `127.0.0.1`, define esto en `.env` y vuelve a crear el gateway:

```bash
CEREBRO_TRUSTED_PROXIES=private_ranges
```

El proxy debe escribir la cabecera él mismo. Los tres ejemplos anteriores lo hacen. No lo definas si otros pueden llegar al gateway desde una red privada, porque podrían declarar cualquier dirección.

Si tu proxy llega al gateway desde una dirección pública (otro servidor, una CDN), pon ahí sus direcciones: si no, el límite de 30 inicios fallidos por dirección cubre a todos tus usuarios a la vez.

El gateway además limita el cuerpo de las peticiones a 16 MB (64 KB para `/api/auth`); permite al menos lo mismo en tu proxy.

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
