"""The service does not start with a missing or published root token."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from cerebro_memory.api import create_app
from cerebro_memory.config import Settings


@pytest.mark.parametrize("token", ["", " " * 20, "change-me-dev-token", "change-me-dev-token-memory", "short-token"])
def test_refuses_to_start_without_its_own_root_token(token):
    with pytest.raises(RuntimeError, match="API_TOKEN"), TestClient(create_app(Settings(api_token=token))):
        pass


def test_there_is_no_default_root_token(monkeypatch):
    monkeypatch.delenv("API_TOKEN")
    assert Settings(_env_file=None).api_token == ""


def test_serves_the_openapi_document_but_no_page_that_loads_external_scripts():
    client = TestClient(create_app(Settings(api_token="x" * 32)))
    assert client.get("/openapi.json").status_code == 200
    for path in ("/docs", "/docs/oauth2-redirect", "/redoc"):
        assert client.get(path).status_code == 404, path
