"""Parse the private identity assertion attached by the ASGI auth boundary."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

AUTHENTICATED_PRINCIPAL_HEADER = "x-portal-authenticated-principal"


def principal_from_headers(headers: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return a validated request principal or raise PermissionError.

    The ASGI middleware strips the same header from the client request and
    adds a compact JSON identity only after authenticating the Bearer token.
    """
    encoded = headers.get(AUTHENTICATED_PRINCIPAL_HEADER) if headers else None
    if not isinstance(encoded, str):
        raise PermissionError("Authentication is required.")
    try:
        principal = json.loads(encoded)
    except json.JSONDecodeError as exc:
        raise PermissionError("Authentication is required.") from exc
    if not isinstance(principal, dict):
        raise PermissionError("Authentication is required.")
    if principal.get("role") not in {"student", "admin"}:
        raise PermissionError("Authentication is required.")
    scopes = principal.get("scopes")
    allowed_scopes = {"portal:read", "portal:write"} if principal["role"] == "student" else {"portal:read"}
    if not isinstance(scopes, list) or any(not isinstance(scope, str) for scope in scopes):
        raise PermissionError("Authentication is required.")
    if not set(scopes).issubset(allowed_scopes):
        raise PermissionError("Authentication is required.")
    user_id = principal.get("user_id")
    if type(user_id) is not int or user_id < 1:
        raise PermissionError("Authentication is required.")
    return {"user_id": user_id, "role": principal["role"], "scopes": set(scopes)}
