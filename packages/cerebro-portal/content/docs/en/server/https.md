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

## Client addresses {#client-addresses}

Failed sign-ins are limited per client address, so the server should know it. The gateway does not believe an `X-Forwarded-For` header unless told to: behind your proxy every client looks like the proxy, and anyone can block an account for everybody for 15 minutes. With the proxy on the same host and the gateway on `127.0.0.1`, set this in `.env` and recreate the gateway:

```bash
CEREBRO_TRUSTED_PROXIES=private_ranges
```

The proxy must set the header itself. Caddy does; with nginx add `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`. Do not set it if others can reach the gateway from a private network, since they could claim any address.

If your proxy reaches the gateway from a public address (another server, a CDN), list its addresses there: otherwise the per-address limit of 30 failed sign-ins covers all your users at once.

The gateway also limits request bodies to 16 MB (64 KB for `/api/auth`); give your proxy at least as much (nginx: `client_max_body_size 16m;`).

## The public address

Set it in `.env` and recreate the two services that announce it:

```bash
CEREBRO_PUBLIC_URL=https://cerebro.example.com
```

```bash
docker compose --profile full up -d cerebro-auth-api cerebro-mcp
```

Without it the address is taken from the request: the `Host` your proxy keeps and the scheme it forwards. Set it anyway: it does not depend on headers.

Assistants that [sign in from the client](/docs/agents/connect#sign-in-from-the-client) need a certificate they trust and must be able to reach `/mcp`, `/.well-known/` and `/api/auth/oauth/`.

## Check it

```bash
curl https://cerebro.example.com/health
curl https://cerebro.example.com/api/memory/health
```

## Without a domain

A private network such as a VPN keeps the instance off the internet. Set `CEREBRO_GATEWAY_BIND` to the server's address in that network. Hosted assistants cannot reach it there.
