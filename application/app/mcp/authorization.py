import hmac
import json
import os
from dataclasses import dataclass


class AuthorizationError(Exception):
    """Raised when a credential is missing or lacks a permission."""


@dataclass(frozen=True)
class Authorization:
    permissions: frozenset[str]

    def require(self, permission: str) -> None:
        if permission not in self.permissions:
            raise AuthorizationError(f"Permission '{permission}' is required.")


def load_authorization() -> Authorization:
    """Authenticate the configured process credential and load its permissions."""
    token = os.getenv("MCP_AUTH_TOKEN")
    credentials_json = os.getenv("MCP_CREDENTIALS_JSON")

    if not token or not credentials_json:
        raise AuthorizationError("MCP credentials are not configured.")

    try:
        credentials = json.loads(credentials_json)
    except json.JSONDecodeError as exc:
        raise AuthorizationError("MCP credential configuration is invalid.") from exc

    if not isinstance(credentials, dict):
        raise AuthorizationError("MCP credential configuration must be a JSON object.")

    permissions = None

    for configured_token, configured_permissions in credentials.items():
        if isinstance(configured_token, str) and hmac.compare_digest(
            token, configured_token
        ):
            permissions = configured_permissions
            break

    if permissions is None:
        raise AuthorizationError("Invalid MCP credentials.")

    allowed_permissions = {"read", "write", "delete"}

    if not isinstance(permissions, list) or not all(
        isinstance(permission, str) and permission in allowed_permissions
        for permission in permissions
    ):
        raise AuthorizationError("Configured MCP permissions are invalid.")

    return Authorization(frozenset(permissions))
