"""`AuthClient` must route each method to the correct endpoint/verb/body of the
cerebro-auth API -- same criterion as test_flows_client.py. `login()` gets its own
class: it must NOT send this client's own `Authorization` header (see
`AuthClient.login`/`BaseClient._request`)."""

from __future__ import annotations

import os
import stat

import httpx
import pytest

from cerebro_clients.auth_client import AuthClient
from cerebro_clients.base import CerebroAPIError, CerebroConnectionError

from ._helpers import BytesTransport, RaisingTransport, RecordingTransport


def make_client(transport, **kwargs) -> AuthClient:
    return AuthClient(base_url="http://test-auth", token="tok-abc", agent="test-agent", transport=transport, **kwargs)


def test_auth_and_agent_headers_are_set():
    transport = RecordingTransport()
    make_client(transport).list_users()
    headers = transport.last["headers"]
    assert headers["authorization"] == "Bearer tok-abc"
    assert headers["x-agent-name"] == "test-agent"


class TestUsers:
    def test_create_user_minimal(self):
        transport = RecordingTransport()
        make_client(transport).create_user("Jose")
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/users"
        assert transport.last["json"] == {"name": "Jose", "access_level": "user"}

    def test_create_user_with_email_and_access_level(self):
        transport = RecordingTransport()
        make_client(transport).create_user("Jose", email="jose@example.com", access_level="admin")
        assert transport.last["json"] == {
            "name": "Jose",
            "access_level": "admin",
            "email": "jose@example.com",
        }

    def test_create_user_with_password(self):
        transport = RecordingTransport()
        make_client(transport).create_user("Jose", password="a-long-password")
        assert transport.last["json"]["password"] == "a-long-password"

    def test_set_password_as_admin(self):
        transport = RecordingTransport()
        make_client(transport).set_password("jose", "a-long-password")
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/users/jose/password"
        assert transport.last["json"] == {"password": "a-long-password"}

    def test_set_password_with_current_password(self):
        transport = RecordingTransport()
        make_client(transport).set_password("jose", "new-long-password", current_password="old-long-password")
        assert transport.last["json"] == {"password": "new-long-password", "current_password": "old-long-password"}

    def test_list_users(self):
        transport = RecordingTransport(response_json=[])
        make_client(transport).list_users()
        assert transport.last["method"] == "GET"
        assert transport.last["path"] == "/users"


class TestGroups:
    def test_create_group(self):
        transport = RecordingTransport()
        make_client(transport).create_group("eng", "Engineering")
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/groups"
        assert transport.last["json"] == {"slug": "eng", "name": "Engineering"}

    def test_set_group_scopes_minimal(self):
        transport = RecordingTransport()
        make_client(transport).set_group_scopes("eng", ["memory", "docs"])
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/groups/eng/scopes"
        assert transport.last["json"] == {"allowed_modules": ["memory", "docs"]}

    def test_set_group_scopes_with_module_scopes(self):
        transport = RecordingTransport()
        make_client(transport).set_group_scopes("eng", ["memory"], module_scopes={"memory": ["read"]})
        assert transport.last["json"] == {
            "allowed_modules": ["memory"],
            "module_scopes": {"memory": ["read"]},
        }

    def test_add_group_member(self):
        transport = RecordingTransport()
        make_client(transport).add_group_member("eng", "jose")
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/groups/eng/members"
        assert transport.last["json"] == {"user": "jose"}


class TestTokens:
    def test_create_token_minimal(self):
        transport = RecordingTransport()
        make_client(transport).create_token("agente-x", ["read"])
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/tokens"
        assert transport.last["json"] == {"name": "agente-x", "scopes": ["read"]}

    def test_create_token_full(self):
        transport = RecordingTransport()
        make_client(transport).create_token(
            "agente-x",
            ["read", "write"],
            allowed_modules=["memory"],
            module_scopes={"memory": ["read"]},
            user="jose",
            access_level="admin",
            value="cauth_provided-secret",
        )
        assert transport.last["json"] == {
            "name": "agente-x",
            "scopes": ["read", "write"],
            "allowed_modules": ["memory"],
            "module_scopes": {"memory": ["read"]},
            "user": "jose",
            "access_level": "admin",
            "value": "cauth_provided-secret",
        }

    def test_list_tokens(self):
        transport = RecordingTransport(response_json=[])
        make_client(transport).list_tokens()
        assert transport.last["method"] == "GET"
        assert transport.last["path"] == "/tokens"

    def test_revoke_token(self):
        transport = RecordingTransport()
        make_client(transport).revoke_token("agente-x")
        assert transport.last["method"] == "DELETE"
        assert transport.last["path"] == "/tokens/agente-x"


class TestBackup:
    def test_streams_response_body_to_dest_file(self, tmp_path):
        transport = BytesTransport(content=b"-- pg_dump output --")
        dest = tmp_path / "dump.sql"

        make_client(transport).backup(dest)

        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/backup"
        assert dest.read_bytes() == b"-- pg_dump output --"

    def test_sends_this_client_own_auth_header(self, tmp_path):
        transport = BytesTransport(content=b"data")
        make_client(transport).backup(tmp_path / "dump.sql")
        assert transport.last["headers"]["authorization"] == "Bearer tok-abc"

    def test_error_response_raises_and_writes_no_file(self, tmp_path):
        transport = BytesTransport(status_code=403, detail_json={"detail": "admin access required"})
        dest = tmp_path / "dump.sql"

        with pytest.raises(CerebroAPIError) as exc_info:
            make_client(transport).backup(dest)

        assert exc_info.value.status_code == 403
        assert exc_info.value.detail == "admin access required"
        assert not dest.exists()

    def test_connection_failure_raises_cerebro_connection_error(self, tmp_path):
        client = make_client(RaisingTransport())
        with pytest.raises(CerebroConnectionError):
            client.backup(tmp_path / "dump.sql")


class TestLogin:
    def test_login_sends_token_in_body(self):
        transport = RecordingTransport(response_json={"name": "agente-x", "access_level": "admin", "allowed_modules": []})
        result = make_client(transport).login("token-being-checked")
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/login"
        assert transport.last["json"] == {"token": "token-being-checked"}
        assert result == {"name": "agente-x", "access_level": "admin", "allowed_modules": []}

    def test_login_does_not_send_this_client_own_auth_header(self):
        # The client was built with its own token ("tok-abc", see make_client), but
        # login() validates a *different* token given as an argument -- it must not
        # leak the client's own Authorization header on this one request.
        transport = RecordingTransport(response_json={"name": "x", "access_level": "user", "allowed_modules": []})
        make_client(transport).login("some-other-token")
        headers = transport.last["headers"]
        assert "authorization" not in headers
        # the agent header is unrelated to auth and is still expected to go through
        assert headers["x-agent-name"] == "test-agent"

    def test_login_failure_raises_cerebro_api_error(self):
        transport = RecordingTransport(response_json={"detail": "invalid token"}, status_code=401)
        client = make_client(transport)
        with pytest.raises(CerebroAPIError) as exc_info:
            client.login("bad-token")
        assert exc_info.value.status_code == 401
        assert exc_info.value.detail == "invalid token"


class TestErrorPropagation:
    def test_http_error_raises_cerebro_api_error(self):
        transport = RecordingTransport(response_json={"detail": "user not found"}, status_code=404)
        client = make_client(transport)
        with pytest.raises(CerebroAPIError) as exc_info:
            client.revoke_token("no-existe")
        assert exc_info.value.status_code == 404

    def test_connection_failure_raises_cerebro_connection_error(self):
        client = make_client(RaisingTransport())
        with pytest.raises(CerebroConnectionError):
            client.list_users()

    def test_connection_failure_on_login_raises_cerebro_connection_error(self):
        client = make_client(RaisingTransport())
        with pytest.raises(CerebroConnectionError):
            client.login("some-token")


class TestPasswordLogin:
    def test_login_password_posts_credentials_without_own_auth_header(self):
        transport = RecordingTransport(response_json={"token": "cbra_x", "expires_at": "2026-01-01T00:00:00Z"})
        result = make_client(transport).login_password("jose", "a-long-password")
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/login/password"
        assert transport.last["json"] == {"name": "jose", "password": "a-long-password"}
        assert "authorization" not in transport.last["headers"]
        assert result["token"] == "cbra_x"

    def test_login_password_failure_raises_api_error(self):
        transport = RecordingTransport(response_json={"detail": "invalid username or password"}, status_code=401)
        with pytest.raises(CerebroAPIError) as exc_info:
            make_client(transport).login_password("jose", "wrong-password")
        assert exc_info.value.status_code == 401

    def test_logout_uses_own_bearer_token(self):
        transport = RecordingTransport(response_json={"status": "logged_out"})
        make_client(transport).logout()
        assert transport.last["method"] == "POST"
        assert transport.last["path"] == "/logout"
        assert transport.last["headers"]["authorization"] == "Bearer tok-abc"


class TestMyAccount:
    def test_me_and_sessions(self):
        transport = RecordingTransport()
        client = make_client(transport)
        for call, method, path in (
            (client.me, "GET", "/me"),
            (client.my_sessions, "GET", "/me/sessions"),
            (client.close_other_sessions, "DELETE", "/me/sessions"),
        ):
            call()
            assert (transport.last["method"], transport.last["path"]) == (method, path)

    def test_update_me(self):
        transport = RecordingTransport()
        make_client(transport).update_me("jose@example.com")
        assert (transport.last["method"], transport.last["path"]) == ("PATCH", "/me")
        assert transport.last["json"] == {"email": "jose@example.com"}

    def test_close_session(self):
        transport = RecordingTransport()
        make_client(transport).close_session("abc")
        assert (transport.last["method"], transport.last["path"]) == ("DELETE", "/me/sessions/abc")

    def test_login_password_sends_the_origin_only_when_given(self):
        transport = RecordingTransport()
        client = make_client(transport)
        client.login_password("jose", "a-long-password")
        assert "origin" not in transport.last["json"]
        client.login_password("jose", "a-long-password", remember=True, origin="cli")
        assert transport.last["json"]["origin"] == "cli"


def test_a_download_that_breaks_leaves_the_previous_file_alone(tmp_path):
    def handler(request):
        def body():
            yield b"-- partial"
            raise httpx.RemoteProtocolError("peer closed connection", request=request)

        return httpx.Response(200, content=body())

    dest = tmp_path / "backup.sql"
    dest.write_text("yesterday's")
    with pytest.raises(CerebroConnectionError):
        make_client(httpx.MockTransport(handler)).backup(dest)
    assert dest.read_text() == "yesterday's"
    assert list(tmp_path.iterdir()) == [dest]


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_a_backup_is_readable_by_its_owner_only_from_the_first_byte(tmp_path):
    dest = tmp_path / "backup.sql"
    stale = tmp_path / "backup.sql.part"
    stale.write_text("left over")
    stale.chmod(0o644)
    modes: list[int] = []

    def handler(_request):
        def body():
            yield b"x" * 70000  # more than one chunk, so the file exists while the body still arrives
            modes.append(stat.S_IMODE(stale.stat().st_mode))
            yield b"y"

        return httpx.Response(200, content=body())

    previous = os.umask(0o022)
    try:
        make_client(httpx.MockTransport(handler)).backup(dest)
    finally:
        os.umask(previous)
    assert modes == [0o600]
    assert stat.S_IMODE(dest.stat().st_mode) == 0o600
