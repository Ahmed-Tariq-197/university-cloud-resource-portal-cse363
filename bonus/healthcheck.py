"""Container health probe that does not create an unauthenticated MCP route."""

from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app import create_app
from app.services.health_service import check_database_connection


def main() -> None:
    app = create_app()
    with app.app_context():
        check_database_connection()

    request = Request(
        "http://127.0.0.1:8001/mcp",
        data=json.dumps({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/list",
            "params": {},
        }).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=4) as response:
            raise RuntimeError(f"MCP endpoint unexpectedly accepted an unauthenticated request (HTTP {response.status}).")
    except HTTPError as exc:
        if exc.code != 401:
            raise RuntimeError(f"MCP endpoint health probe expected HTTP 401, received HTTP {exc.code}.") from exc
    except URLError as exc:
        raise RuntimeError("MCP endpoint is not responding on port 8001.") from exc

    print("healthy: database reachable; MCP endpoint responds and rejects missing Bearer token")


if __name__ == "__main__":
    main()
