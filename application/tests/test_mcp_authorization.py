import pytest

from app.mcp.authorization import (
    AuthorizationError,
    load_authorization,
)


def test_missing_token_is_rejected(monkeypatch):
    monkeypatch.delenv("MCP_AUTH_TOKEN", raising=False)
    monkeypatch.setenv(
        "MCP_CREDENTIALS_JSON",
        '{"test-token":["read"]}',
    )

    with pytest.raises(AuthorizationError, match="not configured"):
        load_authorization()


def test_missing_credentials_configuration_is_rejected(monkeypatch):
    monkeypatch.setenv("MCP_AUTH_TOKEN", "test-token")
    monkeypatch.delenv("MCP_CREDENTIALS_JSON", raising=False)

    with pytest.raises(AuthorizationError, match="not configured"):
        load_authorization()


def test_invalid_credentials_json_is_rejected(monkeypatch):
    monkeypatch.setenv("MCP_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("MCP_CREDENTIALS_JSON", "{invalid-json")

    with pytest.raises(AuthorizationError, match="configuration is invalid"):
        load_authorization()


def test_unknown_token_is_rejected(monkeypatch):
    monkeypatch.setenv("MCP_AUTH_TOKEN", "unknown-token")
    monkeypatch.setenv(
        "MCP_CREDENTIALS_JSON",
        '{"valid-token":["read","write"]}',
    )

    with pytest.raises(AuthorizationError, match="Invalid MCP credentials"):
        load_authorization()


def test_invalid_permission_configuration_is_rejected(monkeypatch):
    monkeypatch.setenv("MCP_AUTH_TOKEN", "test-token")
    monkeypatch.setenv(
        "MCP_CREDENTIALS_JSON",
        '{"test-token":["read","admin"]}',
    )

    with pytest.raises(AuthorizationError, match="permissions are invalid"):
        load_authorization()


def test_valid_credentials_load_all_permissions(monkeypatch):
    monkeypatch.setenv("MCP_AUTH_TOKEN", "test-token")
    monkeypatch.setenv(
        "MCP_CREDENTIALS_JSON",
        '{"test-token":["read","write","delete"]}',
    )

    authorization = load_authorization()

    assert authorization.permissions == frozenset({"read", "write", "delete"})


def test_read_permission_does_not_imply_write_or_delete(monkeypatch):
    monkeypatch.setenv("MCP_AUTH_TOKEN", "read-only-token")
    monkeypatch.setenv(
        "MCP_CREDENTIALS_JSON",
        '{"read-only-token":["read"]}',
    )

    authorization = load_authorization()

    authorization.require("read")

    with pytest.raises(AuthorizationError):
        authorization.require("write")

    with pytest.raises(AuthorizationError):
        authorization.require("delete")
