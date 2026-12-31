"""uvicorn entrypoint: `python -m cerebro_hooks.main` or `uvicorn cerebro_hooks.main:app`."""

import logging

import uvicorn

from cerebro_hooks.api import app  # noqa: F401  (re-exported for `uvicorn cerebro_hooks.main:app`)
from cerebro_hooks.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main() -> None:
    settings = get_settings()
    uvicorn.run("cerebro_hooks.main:app", host=settings.app_host, port=settings.app_port, reload=False)


if __name__ == "__main__":
    main()
