# HTTPS and reverse proxy

The gateway serves everything on one port of `127.0.0.1`. To reach it from outside, put a proxy with HTTPS in front.

## With Caddy

One block is enough, and Caddy gets the certificate by itself:

```
cerebro.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

## With nginx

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

The long timeout lets a large backup download.

## The public address

Set it in `.env` and recreate the two services that announce it:

```bash
CEREBRO_PUBLIC_URL=https://cerebro.example.com
```

```bash
docker compose --profile full up -d cerebro-auth-api cerebro-mcp
```

Without it the address is taken from what your proxy forwards, which the gateway accepts from a proxy on a private or loopback address. Set it anyway: it does not depend on headers.

Assistants that [sign in from the client](/docs/agents/connect#sign-in-from-the-client) need a certificate they trust and must be able to reach `/mcp`, `/.well-known/` and `/api/auth/oauth/`.

## Check it

```bash
curl https://cerebro.example.com/health
curl https://cerebro.example.com/api/memory/health
```

## Without a domain

A private network such as a VPN keeps the instance off the internet. Set `CEREBRO_GATEWAY_BIND` to the server's address in that network. Hosted assistants cannot reach it there.
