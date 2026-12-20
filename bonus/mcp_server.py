"""Authenticated Streamable HTTP MCP server for the cloud resource portal.

All reads and writes are delegated to app.services.*. This adapter contains no
SQLAlchemy models, SQL statements, or direct database queries.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
from typing import Any

import anyio
from flask import Flask
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.transport_security import TransportSecuritySettings

from app import create_app
from app.services import booking_service, server_service
from app.services.booking_service import BookingError
from app.services.mcp_identity_service import get_active_user_identity
from bonus.auth_tokens import verify_agent_token
from bonus.request_identity import AUTHENTICATED_PRINCIPAL_HEADER, principal_from_headers
from bonus.validation import parse_booking_window


LOGGER = logging.getLogger("portal.mcp")
APP: Flask = create_app()
MCP = MCPServer("University Cloud Resource Portal")


def _default_scopes(role: str) -> set[str]:
    if role == "student":
        return {"portal:read", "portal:write"}
    if role == "admin":
        return {"portal:read"}
    return set()


def _verify_jwt(token: str) -> dict[str, Any] | None:
    return verify_agent_token(token)


def _verify_api_token(token: str) -> dict[str, Any] | None:
    raw = os.environ.get("MCP_API_TOKENS_JSON", "{}").strip() or "{}"
    try:
        mapping = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("MCP_API_TOKENS_JSON must be valid JSON.") from exc
    if not isinstance(mapping, dict):
        raise RuntimeError("MCP_API_TOKENS_JSON must be a JSON object.")

    matched = None
    # Compare against every configured token; do not log or echo submitted keys.
    for configured_token, metadata in mapping.items():
        if isinstance(configured_token, str) and hmac.compare_digest(token, configured_token):
            matched = metadata
    if matched is None:
        return None
    if not isinstance(matched, dict):
        return None
    user_id = matched.get("user_id")
    if type(user_id) is not int or user_id < 1:
        return None
    role = matched.get("role")
    scopes = matched.get("scopes", [])
    if role not in {"student", "admin"} or not isinstance(scopes, list):
        return None
    if any(not isinstance(scope, str) for scope in scopes):
        return None
    normalized_scopes = set(scopes)
    if not normalized_scopes.issubset(_default_scopes(role)):
        return None
    return {"user_id": user_id, "role": role, "scopes": normalized_scopes, "source": "api-token"}


def _resolve_principal(token: str) -> dict[str, Any] | None:
    if not isinstance(token, str) or not token.isascii() or len(token) < 32 or len(token) > 8192:
        return None
    principal = _verify_jwt(token)
    if principal is None:
        principal = _verify_api_token(token)
    if principal is None:
        return None

    # Verify live account status and role against the portal's service layer.
    with APP.app_context():
        identity = get_active_user_identity(principal["user_id"])
    if not identity or identity["role"] != principal["role"]:
        return None
    if identity.get("must_change_password"):
        return None
    principal["display_role"] = identity["role"]
    return principal


def _require_principal(ctx: Context, *, role: str | None = None, scope: str = "portal:read") -> dict[str, Any]:
    """Read the principal attached to this exact authenticated HTTP request.

    The SDK injects a request-scoped Context with transport headers. The ASGI
    middleware strips any client-supplied copy of the private identity header
    and adds a verified assertion before the SDK constructs this tool context.
    """
    try:
        principal = principal_from_headers(getattr(ctx, "headers", None))
    except PermissionError:
        raise PermissionError("Authentication is required.") from None
    if scope not in principal["scopes"]:
        raise PermissionError("This token does not have permission for this operation.")
    if role is not None and principal["role"] != role:
        raise PermissionError("This operation is restricted to student accounts.")
    return principal


def _run_in_portal(fn, *args):
    """Execute an existing synchronous portal service in a clean app context."""
    with APP.app_context():
        return fn(*args)


def _available_server_dicts(query: str, min_cpu_cores: int, min_ram_gb: int, limit: int):
    with APP.app_context():
        servers = server_service.list_servers(query=query, status="available", os_filter="")
        return [_server_dict(server) for server in servers
                if server.cpu_cores >= min_cpu_cores and server.ram_gb >= min_ram_gb][:limit]


def _student_booking_dicts(user_id: int, limit: int):
    with APP.app_context():
        bookings = booking_service.list_student_bookings(user_id, limit)
        return [_booking_dict(booking) for booking in bookings]


def _server_dict(server) -> dict[str, Any]:
    return {
        "id": server.id,
        "name": server.name,
        "cpu_cores": server.cpu_cores,
        "ram_gb": server.ram_gb,
        "storage_gb": server.storage_gb,
        "operating_system": server.operating_system,
        "description": server.description,
        "status": server.status,
    }


def _booking_dict(booking) -> dict[str, Any]:
    return {
        "id": booking.id,
        "server_id": booking.server_id,
        "server_name": booking.server.name if booking.server else None,
        "start_time": booking.start_time.isoformat(),
        "end_time": booking.end_time.isoformat(),
        "purpose": booking.purpose,
        "status": booking.status,
        "created_at": booking.created_at.isoformat() if booking.created_at else None,
    }


@MCP.tool(structured_output=False)
async def list_available_servers(ctx: Context, query: str = "", min_cpu_cores: int = 0,
                                min_ram_gb: int = 0, limit: int = 20) -> dict[str, Any]:
    """Find available simulated portal servers, optionally filtering by name/OS, CPU, and RAM.

    Read-only. Results are limited to 50 records and contain inventory metadata only.
    """
    principal = _require_principal(ctx)
    if not isinstance(query, str) or len(query) > 80:
        raise ValueError("query must be a string of at most 80 characters.")
    if type(min_cpu_cores) is not int or type(min_ram_gb) is not int:
        raise ValueError("CPU and RAM filters must be integers.")
    if not 0 <= min_cpu_cores <= 256 or not 0 <= min_ram_gb <= 4096:
        raise ValueError("CPU and RAM filters are outside the supported range.")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("limit must be an integer between 1 and 50.")
    try:
        result = await anyio.to_thread.run_sync(
            lambda: _available_server_dicts(query.strip(), min_cpu_cores, min_ram_gb, limit)
        )
    except Exception as exc:
        LOGGER.error("mcp_tool name=list_available_servers caller=%s status=error error_type=%s",
                     principal["user_id"], type(exc).__name__)
        return {"ok": False, "error": "The portal service could not complete the inventory request."}
    LOGGER.info("mcp_tool name=list_available_servers caller=%s status=success", principal["user_id"])
    return {"ok": True, "count": len(result), "servers": result}


@MCP.tool(structured_output=False)
async def check_server_availability(ctx: Context, server_id: int, start_time: str, end_time: str) -> dict[str, Any]:
    """Check whether a server can accept a booking in a future ISO-8601 time window.

    Read-only. Timestamps must include Z or an explicit UTC offset.
    """
    principal = _require_principal(ctx)
    if type(server_id) is not int or server_id < 1:
        raise ValueError("server_id must be a positive integer.")
    start, end = parse_booking_window(start_time, end_time)

    def check():
        server = server_service.get_server(server_id)
        if server is None:
            return None
        overlap = booking_service.find_overlap(server_id, start, end)
        available = server.status == "available" and overlap is None
        return {
            "server_id": server.id,
            "server_name": server.name,
            "server_status": server.status,
            "available": available,
            "reason": None if available else (
                "The server is not marked available." if server.status != "available"
                else f"Approved booking #{overlap.id} overlaps this time window."
            ),
        }

    try:
        result = await anyio.to_thread.run_sync(lambda: _run_in_portal(check))
    except Exception as exc:
        LOGGER.error("mcp_tool name=check_server_availability caller=%s status=error error_type=%s",
                     principal["user_id"], type(exc).__name__)
        return {"ok": False, "error": "The portal service could not complete the availability check."}
    if result is None:
        LOGGER.info("mcp_tool name=check_server_availability caller=%s status=not_found", principal["user_id"])
        return {"ok": False, "error": "Server not found."}
    LOGGER.info("mcp_tool name=check_server_availability caller=%s status=success", principal["user_id"])
    return {"ok": True, **result, "start_time": start.isoformat(), "end_time": end.isoformat()}


@MCP.tool(structured_output=False)
async def list_my_bookings(ctx: Context, limit: int = 10) -> dict[str, Any]:
    """List the authenticated student's own booking requests, newest first.

    Read-only and scoped to the caller; no student_id argument is accepted.
    """
    principal = _require_principal(ctx, role="student")
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("limit must be an integer between 1 and 20.")
    try:
        rows = await anyio.to_thread.run_sync(
            lambda: _student_booking_dicts(principal["user_id"], limit)
        )
    except Exception as exc:
        LOGGER.error("mcp_tool name=list_my_bookings caller=%s status=error error_type=%s",
                     principal["user_id"], type(exc).__name__)
        return {"ok": False, "error": "The portal service could not complete the booking lookup."}
    LOGGER.info("mcp_tool name=list_my_bookings caller=%s status=success", principal["user_id"])
    return {"ok": True, "count": len(rows), "bookings": rows}


@MCP.tool(structured_output=False)
async def create_booking_request(ctx: Context, server_id: int, start_time: str, end_time: str, purpose: str) -> dict[str, Any]:
    """Create a pending booking request for the authenticated student.

    Write operation. Checks the server state and approved overlaps before calling the portal booking service.
    """
    principal = _require_principal(ctx, role="student", scope="portal:write")
    if type(server_id) is not int or server_id < 1:
        raise ValueError("server_id must be a positive integer.")
    if not isinstance(purpose, str) or not purpose.strip() or len(purpose.strip()) > 1000:
        raise ValueError("purpose must contain 1 to 1,000 characters.")
    start, end = parse_booking_window(start_time, end_time)

    def create():
        server = server_service.get_server(server_id)
        if server is None:
            raise BookingError("Unknown server.")
        if server.status != "available":
            raise BookingError("This server is not currently marked available.")
        conflict = booking_service.find_overlap(server_id, start, end)
        if conflict is not None:
            raise BookingError(f"The requested window overlaps approved booking #{conflict.id}.")
        booking = booking_service.create_request(
            student_id=principal["user_id"], server_id=server_id,
            start=start, end=end, purpose=purpose.strip(),
        )
        return _booking_dict(booking)

    try:
        result = await anyio.to_thread.run_sync(lambda: _run_in_portal(create))
    except (BookingError, ValueError) as exc:
        LOGGER.info("mcp_tool name=create_booking_request caller=%s status=rejected", principal["user_id"])
        return {"ok": False, "error": str(exc)}
    except Exception as exc:
        LOGGER.error("mcp_tool name=create_booking_request caller=%s status=error error_type=%s",
                     principal["user_id"], type(exc).__name__)
        return {"ok": False, "error": "The portal service could not create the booking request."}
    LOGGER.info("mcp_tool name=create_booking_request caller=%s status=success", principal["user_id"])
    return {"ok": True, "message": "Booking request created with pending status.", "booking": result}


@MCP.tool(structured_output=False)
async def cancel_my_booking(ctx: Context, booking_id: int) -> dict[str, Any]:
    """Cancel one of the authenticated student's own pending or approved bookings.

    Write operation. The portal service enforces ownership and cancellable status.
    """
    principal = _require_principal(ctx, role="student", scope="portal:write")
    if type(booking_id) is not int or booking_id < 1:
        raise ValueError("booking_id must be a positive integer.")
    def cancel():
        with APP.app_context():
            booking = booking_service.cancel_request(booking_id, principal["user_id"])
            return {"id": booking.id, "status": booking.status}

    try:
        result = await anyio.to_thread.run_sync(cancel)
    except BookingError as exc:
        LOGGER.info("mcp_tool name=cancel_my_booking caller=%s status=rejected", principal["user_id"])
        return {"ok": False, "error": str(exc)}
    except Exception as exc:
        LOGGER.error("mcp_tool name=cancel_my_booking caller=%s status=error error_type=%s",
                     principal["user_id"], type(exc).__name__)
        return {"ok": False, "error": "The portal service could not cancel the booking."}
    LOGGER.info("mcp_tool name=cancel_my_booking caller=%s status=success", principal["user_id"])
    return {"ok": True, "message": "Booking cancelled.", "booking": result}


class BearerAuthMiddleware:
    """Require a valid mapped Bearer token before every HTTP request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        authorization_values = [
            value for key, value in scope.get("headers", []) if key.lower() == b"authorization"
        ]
        if len(authorization_values) != 1:
            LOGGER.warning("mcp_auth_rejected reason=missing_or_ambiguous")
            await self._unauthorized(send)
            return
        authorization = authorization_values[0].decode("latin-1")
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            LOGGER.warning("mcp_auth_rejected reason=missing_or_malformed")
            await self._unauthorized(send)
            return
        try:
            principal = await anyio.to_thread.run_sync(_resolve_principal, token.strip())
        except RuntimeError:
            LOGGER.error("mcp_auth_configuration_error")
            await self._unauthorized(send)
            return
        except Exception as exc:
            LOGGER.error("mcp_auth_backend_error error_type=%s", type(exc).__name__)
            await self._service_unavailable(send)
            return
        if principal is None:
            LOGGER.warning("mcp_auth_rejected reason=invalid_or_inactive")
            await self._unauthorized(send)
            return

        # Remove any client-supplied copy of the private handoff header, then
        # attach a compact identity assertion verified by this middleware.
        forwarded_headers = [
            (key, value) for key, value in scope.get("headers", [])
            if key.lower() != AUTHENTICATED_PRINCIPAL_HEADER.encode("ascii")
        ]
        safe_identity = {
            "user_id": principal["user_id"],
            "role": principal["role"],
            "scopes": sorted(principal["scopes"]),
        }
        forwarded_headers.append((
            AUTHENTICATED_PRINCIPAL_HEADER.encode("ascii"),
            json.dumps(safe_identity, separators=(",", ":")).encode("ascii"),
        ))
        scope["headers"] = forwarded_headers
        await self.app(scope, receive, send)

    @staticmethod
    async def _unauthorized(send):
        body = b'{"error":"unauthorized","message":"A valid Bearer token is required."}'
        await send({"type": "http.response.start", "status": 401,
                    "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})

    @staticmethod
    async def _service_unavailable(send):
        body = b'{"error":"temporarily_unavailable","message":"The authentication service is unavailable."}'
        await send({"type": "http.response.start", "status": 503,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


def _validate_security_configuration() -> None:
    secret = os.environ.get("MCP_JWT_SECRET", "")
    if len(secret) < 32 or "replace-with" in secret.lower() or "change-me" in secret.lower():
        raise RuntimeError("Set a distinct random MCP_JWT_SECRET containing at least 32 characters.")
    raw = os.environ.get("MCP_API_TOKENS_JSON", "{}").strip() or "{}"
    try:
        mapping = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("MCP_API_TOKENS_JSON must be valid JSON.") from exc
    if not isinstance(mapping, dict):
        raise RuntimeError("MCP_API_TOKENS_JSON must be a JSON object.")
    for configured_token, metadata in mapping.items():
        if not isinstance(configured_token, str) or not configured_token.isascii() or len(configured_token) < 32:
            raise RuntimeError("Each configured MCP API token must be at least 32 characters.")
        if not isinstance(metadata, dict) or metadata.get("role") not in {"student", "admin"}:
            raise RuntimeError("Each MCP API token must map to a user_id and a valid role.")
        mapped_user_id = metadata.get("user_id")
        if type(mapped_user_id) is not int or mapped_user_id < 1:
            raise RuntimeError("Each MCP API token must map to a positive integer user_id.")
        scopes = metadata.get("scopes", [])
        if not isinstance(scopes, list) or any(not isinstance(scope, str) for scope in scopes):
            raise RuntimeError("MCP API token scopes must be a JSON string array.")
        if not set(scopes).issubset(_default_scopes(metadata["role"])):
            raise RuntimeError("MCP API token scopes exceed the mapped role's permissions.")


def _build_asgi_app():
    hosts = [value.strip() for value in os.environ.get(
        "MCP_ALLOWED_HOSTS", "localhost:8001,localhost:*,127.0.0.1:8001,127.0.0.1:*,mcp:8001"
    ).split(",") if value.strip()]
    origins = [value.strip() for value in os.environ.get("MCP_ALLOWED_ORIGINS", "").split(",") if value.strip()]
    security = TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins)
    return BearerAuthMiddleware(MCP.streamable_http_app(
        streamable_http_path="/mcp", stateless_http=True, host="0.0.0.0", transport_security=security,
    ))


_validate_security_configuration()
application = _build_asgi_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(application, host="0.0.0.0", port=int(os.environ.get("MCP_PORT", "8001")), log_level="info")
