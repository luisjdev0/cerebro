# Extender cerebro {#extending-cerebro}

Puedes hacer un fork y agregar lo que necesites. Estas son las convenciones del repositorio.

## Una función nueva {#a-new-feature}

Sigue las [cuatro capas](/docs/server/architecture#four-layers): migración, endpoint, cliente, y herramienta MCP con su comando. Los errores de una herramienta MCP se devuelven como `{"error": "..."}`.

## Un módulo nuevo {#a-new-module}

1. Un paquete en `packages/` con su propio esquema y sus migraciones.
2. Su API valida los tokens contra `cerebro_auth`, incluido su vencimiento.
3. Un servicio en `compose.yaml` y una ruta en `gateway/Caddyfile`.
4. Su cliente en `cerebro-clients`, sus herramientas en `cerebro-mcp` y sus comandos en `cerebro-cli`.

## Mantén al día {#keep-these-in-step}

- El skill en `skills/cerebro/`, cuando cambia una herramienta.
- La colección de Postman, con `python scripts/generate_postman.py`, cuando cambia la API.
- Esta documentación, en inglés y en español, y `CHANGELOG.md`.

Las demás convenciones están en `CLAUDE.md`.
