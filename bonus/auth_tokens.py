"""Short-lived HS256 tokens for the portal's built-in MCP agent.

External Claude/Codex clients use individually mapped opaque API tokens; the
JWT below is only for a currently authenticated user of this application.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time


TOKEN_ISSUER = "university-cloud-resource-portal"
TOKEN_AUDIENCE = "university-cloud-resource-portal-mcp"
TOKEN_LIFETIME_SECONDS = 300


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def create_agent_token(user_id: int, role: str) -> str:
    """Create a five-minute user-scoped JWT for one internal agent request."""
    secret = os.environ.get("MCP_JWT_SECRET", "")
    if len(secret) < 32 or "replace-with" in secret.lower() or "change-me" in secret.lower():
        raise RuntimeError("Set a distinct random MCP_JWT_SECRET containing at least 32 characters.")
    if role not in {"student", "admin"}:
        raise ValueError("Unsupported account role.")

    now = int(time.time())
    scopes = ["portal:read", "portal:write"] if role == "student" else ["portal:read"]
    header = {"alg": "HS256", "typ": "JWT"}
    claims = {
        "iss": TOKEN_ISSUER,
        "aud": TOKEN_AUDIENCE,
        "sub": str(int(user_id)),
        "role": role,
        "scope": scopes,
        "iat": now,
        "exp": now + TOKEN_LIFETIME_SECONDS,
    }
    message = f"{_b64url(json.dumps(header, separators=(',', ':')).encode())}." \
              f"{_b64url(json.dumps(claims, separators=(',', ':')).encode())}"
    signature = hmac.new(secret.encode(), message.encode("ascii"), hashlib.sha256).digest()
    return f"{message}.{_b64url(signature)}"


def verify_agent_token(token: str) -> dict | None:
    """Verify a built-in-agent JWT and return its user/role/scope principal."""
    secret = os.environ.get("MCP_JWT_SECRET", "")
    if len(secret) < 32 or not isinstance(token, str) or not token.isascii() or len(token) > 8192:
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    header_part, claims_part, signature_part = parts
    try:
        header = json.loads(base64.urlsafe_b64decode(header_part + "=" * (-len(header_part) % 4)))
        claims = json.loads(base64.urlsafe_b64decode(claims_part + "=" * (-len(claims_part) % 4)))
        supplied_signature = base64.urlsafe_b64decode(signature_part + "=" * (-len(signature_part) % 4))
    except (ValueError, TypeError, json.JSONDecodeError):
        return None
    if not isinstance(header, dict) or header != {"alg": "HS256", "typ": "JWT"}:
        return None
    if not isinstance(claims, dict):
        return None

    expected_signature = hmac.new(
        secret.encode("utf-8"), f"{header_part}.{claims_part}".encode("ascii"), hashlib.sha256
    ).digest()
    if not hmac.compare_digest(expected_signature, supplied_signature):
        return None

    now = int(time.time())
    if claims.get("iss") != TOKEN_ISSUER or claims.get("aud") != TOKEN_AUDIENCE:
        return None
    if type(claims.get("exp")) is not int or claims["exp"] <= now:
        return None
    if type(claims.get("iat")) is not int or claims["iat"] > now + 30:
        return None
    try:
        user_id = int(claims.get("sub"))
    except (TypeError, ValueError):
        return None
    if user_id < 1:
        return None
    role = claims.get("role")
    scopes = claims.get("scope")
    if role not in {"student", "admin"} or not isinstance(scopes, list):
        return None
    if any(not isinstance(scope, str) for scope in scopes):
        return None
    allowed_scopes = {"portal:read", "portal:write"} if role == "student" else {"portal:read"}
    if not set(scopes).issubset(allowed_scopes):
        return None
    return {"user_id": user_id, "role": role, "scopes": set(scopes), "source": "portal-agent"}
