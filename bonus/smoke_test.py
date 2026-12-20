"""Authenticated read/write smoke test for the deployed Streamable HTTP MCP server.

Run inside the MCP container with MCP_SMOKE_TOKEN supplied as an environment
variable. --write-test creates and cancels one test booking, leaving an audit
record with cancelled status in the portal database.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import datetime, timedelta, timezone


def _data(result):
    if getattr(result, "is_error", False):
        content = getattr(result, "content", []) or []
        detail = " ".join(getattr(item, "text", "") for item in content)
        raise RuntimeError(detail or "MCP tool returned an error.")
    structured = getattr(result, "structured_content", None)
    if structured is not None:
        return structured
    for item in getattr(result, "content", []) or []:
        text = getattr(item, "text", None)
        if isinstance(text, str):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                continue
    return {}


async def _run(write_test: bool) -> None:
    import httpx2
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client

    token = os.environ.get("MCP_SMOKE_TOKEN", "").strip()
    if len(token) < 32:
        raise RuntimeError("Set MCP_SMOKE_TOKEN to a valid user-scoped API token before running this test.")
    url = os.environ.get("MCP_SMOKE_URL", "http://mcp:8001/mcp")

    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=httpx2.Timeout(30.0, read=120.0),
    ) as http_client:
        transport = streamable_http_client(url, http_client=http_client)
        async with Client(transport) as client:
            discovery = await client.list_tools()
            names = sorted(tool.name for tool in discovery.tools)
            required = {"list_available_servers", "check_server_availability", "list_my_bookings",
                        "create_booking_request", "cancel_my_booking"}
            if not required.issubset(set(names)):
                raise RuntimeError("The MCP server did not advertise all expected bonus tools.")
            print("PASS: runtime tool discovery - " + ", ".join(names))

            inventory = _data(await client.call_tool("list_available_servers", {"limit": 10}))
            if not inventory.get("ok"):
                raise RuntimeError("The server inventory read tool did not return success.")
            print(f"PASS: read application inventory ({inventory.get('count', 0)} records returned)")

            bookings = _data(await client.call_tool("list_my_bookings", {"limit": 10}))
            if not bookings.get("ok"):
                raise RuntimeError("The user-scoped bookings read tool did not return success.")
            print(f"PASS: read caller-scoped bookings ({bookings.get('count', 0)} records returned)")

            if not write_test:
                return
            servers = inventory.get("servers", [])
            if not servers:
                raise RuntimeError("No available server exists for the create/cancel test.")
            start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0)
            end = start + timedelta(minutes=15)
            chosen = None
            for server in servers:
                check = _data(await client.call_tool("check_server_availability", {
                    "server_id": server["id"], "start_time": start.isoformat(), "end_time": end.isoformat(),
                }))
                if check.get("ok") and check.get("available"):
                    chosen = server
                    break
            if chosen is None:
                raise RuntimeError("No returned server was free for the integration-test window.")

            created = _data(await client.call_tool("create_booking_request", {
                "server_id": chosen["id"], "start_time": start.isoformat(), "end_time": end.isoformat(),
                "purpose": "CSE363 MCP bonus integration check; cancel immediately.",
            }))
            if not created.get("ok") or not created.get("booking", {}).get("id"):
                raise RuntimeError("Booking create tool did not confirm creation.")
            booking_id = created["booking"]["id"]
            print(f"PASS: create booking request (test record #{booking_id})")
            try:
                cancelled = _data(await client.call_tool("cancel_my_booking", {"booking_id": booking_id}))
                if not cancelled.get("ok") or cancelled.get("booking", {}).get("status") != "cancelled":
                    raise RuntimeError("The booking cancellation tool did not confirm cancellation.")
                print(f"PASS: cancel test booking #{booking_id}")
            except Exception:
                print(f"WARNING: booking #{booking_id} was created but could not be auto-cancelled; cancel it in My Bookings.")
                raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-test", action="store_true", help="Create then cancel one test booking; leaves a cancelled audit row.")
    args = parser.parse_args()
    asyncio.run(_run(args.write_test))


if __name__ == "__main__":
    main()
