"""Strict validation for MCP tool inputs."""

from __future__ import annotations

from datetime import datetime, timezone


def parse_utc_datetime(value: str, field_name: str) -> datetime:
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise ValueError(f"{field_name} must be an ISO-8601 timestamp with a UTC offset.")
    candidate = value.strip()
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid ISO-8601 timestamp.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field_name} must include Z or an explicit UTC offset.")
    return parsed.astimezone(timezone.utc)


def parse_booking_window(start_time: str, end_time: str) -> tuple[datetime, datetime]:
    start = parse_utc_datetime(start_time, "start_time")
    end = parse_utc_datetime(end_time, "end_time")
    if end <= start:
        raise ValueError("end_time must be later than start_time.")
    if start < datetime.now(timezone.utc):
        raise ValueError("start_time must be in the future (UTC).")
    return start, end
