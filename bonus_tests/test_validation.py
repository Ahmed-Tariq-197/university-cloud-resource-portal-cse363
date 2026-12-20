from datetime import datetime, timedelta, timezone

from bonus.validation import parse_booking_window, parse_utc_datetime


def test_parse_utc_datetime_accepts_offset_and_normalizes_to_utc():
    parsed = parse_utc_datetime("2030-01-01T12:00:00+02:00", "start_time")
    assert parsed == datetime(2030, 1, 1, 10, 0, tzinfo=timezone.utc)


def test_parse_utc_datetime_requires_explicit_offset():
    try:
        parse_utc_datetime("2030-01-01T12:00:00", "start_time")
    except ValueError as exc:
        assert "explicit UTC offset" in str(exc)
    else:
        raise AssertionError("A timestamp without an offset was accepted.")


def test_parse_booking_window_rejects_end_before_start():
    future = datetime.now(timezone.utc) + timedelta(days=2)
    try:
        parse_booking_window(future.isoformat(), (future - timedelta(hours=1)).isoformat())
    except ValueError as exc:
        assert "later than" in str(exc)
    else:
        raise AssertionError("A reversed time window was accepted.")


def test_parse_booking_window_rejects_past_start():
    past = datetime.now(timezone.utc) - timedelta(days=1)
    future = datetime.now(timezone.utc) + timedelta(days=1)
    try:
        parse_booking_window(past.isoformat(), future.isoformat())
    except ValueError as exc:
        assert "future" in str(exc)
    else:
        raise AssertionError("A past start time was accepted.")
