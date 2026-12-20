"""Booking workflow and conflict-prevention tests (course requirement:
overlap protection at application AND database level)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.services import booking_service
from app.services.booking_service import BookingError
from tests.conftest import ADMIN_PASSWORD, STUDENT_PASSWORD, login, utcday


def _server_id(app, name):
    from app.extensions import db
    from app.models import Server

    with app.app_context():
        return db.session.query(Server).filter_by(name=name).one().id


def _create_pending(app, student_id, server_id, start, end, purpose="coursework"):
    with app.app_context():
        return booking_service.create_request(student_id, server_id, start, end, purpose).id


def _approve(app, booking_id, admin_id):
    with app.app_context():
        return booking_service.approve_request(booking_id, admin_id, "ok")


def _create_via_ui(client, server_id, start, end, purpose="simulation for CS210"):
    return client.post(
        f"/student/bookings/new/{server_id}",
        data={
            "server_id": str(server_id),
            "start_time": start.strftime("%Y-%m-%dT%H:%M"),
            "end_time": end.strftime("%Y-%m-%dT%H:%M"),
            "purpose": purpose,
        },
        follow_redirects=True,
    )


# ---------------------------------------------------------------- normal flow
def test_valid_booking_created_via_ui(client, users, app):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _server_id(app, "test-srv-1")
    resp = _create_via_ui(client, sid, utcday(1, 9), utcday(1, 12))
    assert resp.status_code == 200
    assert b"Booking request submitted" in resp.data
    assert b"pending" in resp.data

    with app.app_context():
        from app.extensions import db
        from app.models import BookingRequest

        assert db.session.query(BookingRequest).count() == 1


def test_invalid_time_range_rejected(client, users, app):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _server_id(app, "test-srv-1")
    resp = _create_via_ui(client, sid, utcday(2, 9), utcday(1, 9))
    assert b"end time must be later" in resp.data.lower()


def test_end_time_not_after_start_rejected_at_service_level(app, users):
    sid = _server_id(app, "test-srv-1")
    with pytest.raises(BookingError) as exc:
        _create_pending(app, users["alice"], sid, utcday(1, 12), utcday(1, 12))
    assert "end time must be later" in str(exc.value).lower()


def test_past_start_time_rejected(app, users, monkeypatch):
    fixed = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(booking_service, "_utcnow", lambda: fixed)
    sid = _server_id(app, "test-srv-1")
    with pytest.raises(BookingError) as exc:
        _create_pending(
            app, users["alice"], sid,
            fixed - timedelta(minutes=1), fixed + timedelta(hours=1),
        )
    assert "future" in str(exc.value).lower()


def test_future_start_time_accepted(app, users, monkeypatch):
    fixed = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(booking_service, "_utcnow", lambda: fixed)
    sid = _server_id(app, "test-srv-1")
    bid = _create_pending(
        app, users["alice"], sid,
        fixed + timedelta(minutes=1), fixed + timedelta(hours=1),
    )
    from app.extensions import db
    from app.models import BookingRequest

    with app.app_context():
        assert db.session.get(BookingRequest, bid).status == "pending"


def test_start_time_equal_to_current_utc_accepted(app, users, monkeypatch):
    """Boundary: start == now is accepted; start < now is rejected."""
    fixed = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(booking_service, "_utcnow", lambda: fixed)
    sid = _server_id(app, "test-srv-1")
    bid = _create_pending(
        app, users["alice"], sid,
        fixed, fixed + timedelta(hours=1),
    )
    from app.extensions import db
    from app.models import BookingRequest

    with app.app_context():
        assert db.session.get(BookingRequest, bid).status == "pending"


def test_database_rejects_end_before_start(app, users):
    from app.extensions import db
    from app.models import BookingRequest

    with pytest.raises(IntegrityError):
        with app.app_context():
            b = BookingRequest(
                student_id=users["alice"], server_id=_server_id(app, "test-srv-1"),
                start_time=utcday(5, 10), end_time=utcday(5, 9),
                purpose="x", status="pending",
            )
            db.session.add(b)
            db.session.commit()


# ------------------------------------------------------------- overlap rules
def test_overlapping_approved_booking_blocked_at_service_level(app, users):
    sid = _server_id(app, "test-srv-1")
    b1 = _create_pending(app, users["alice"], sid, utcday(1, 9), utcday(1, 12))
    _approve(app, b1, users["admin"])

    b2 = _create_pending(app, users["bob"], sid, utcday(1, 11), utcday(1, 14))
    with pytest.raises(BookingError) as exc:
        _approve(app, b2, users["admin"])
    assert "Conflict" in str(exc.value)
    # The second booking must still be pending.
    from app.extensions import db
    with app.app_context():
        from app.models import BookingRequest

        assert db.session.get(BookingRequest, b2).status == "pending"


def test_adjacent_bookings_allowed(app, users):
    """One booking ending exactly when the next starts is legal: [start, end)."""
    sid = _server_id(app, "test-srv-1")
    b1 = _create_pending(app, users["alice"], sid, utcday(1, 9), utcday(1, 12))
    b2 = _create_pending(app, users["bob"], sid, utcday(1, 12), utcday(1, 15))
    _approve(app, b1, users["admin"])
    _approve(app, b2, users["admin"])
    from app.extensions import db
    from app.models import BookingRequest

    with app.app_context():
        assert db.session.get(BookingRequest, b1).status == "approved"
        assert db.session.get(BookingRequest, b2).status == "approved"


def test_different_servers_can_overlap(app, users):
    s1 = _server_id(app, "test-srv-1")
    s2 = _server_id(app, "test-srv-2")
    b1 = _create_pending(app, users["alice"], s1, utcday(1, 9), utcday(1, 12))
    b2 = _create_pending(app, users["bob"], s2, utcday(1, 9), utcday(1, 12))
    _approve(app, b1, users["admin"])
    _approve(app, b2, users["admin"])


def test_conflict_recheck_happens_at_approval_time(app, users):
    """Two overlapping PENDING requests may coexist; the first approval wins
    and the second approval is rejected by the re-check."""
    sid = _server_id(app, "test-srv-1")
    b1 = _create_pending(app, users["alice"], sid, utcday(1, 9), utcday(1, 12))
    b2 = _create_pending(app, users["bob"], sid, utcday(1, 10), utcday(1, 11))
    _approve(app, b1, users["admin"])
    with pytest.raises(BookingError):
        _approve(app, b2, users["admin"])


def test_maintenance_server_cannot_be_booked_or_approved(app, users):
    """Submission is blocked (server-side), and the approval-time check
    remains as defence in depth for rows inserted directly."""
    sid = _server_id(app, "test-maint")
    with pytest.raises(BookingError) as exc:
        _create_pending(app, users["alice"], sid, utcday(1, 9), utcday(1, 12))
    assert "maintenance" in str(exc.value)

    from app.extensions import db
    from app.models import BookingRequest

    with app.app_context():
        b = BookingRequest(
            student_id=users["alice"], server_id=sid,
            start_time=utcday(1, 9), end_time=utcday(1, 12),
            purpose="x", status="pending",
        )
        db.session.add(b)
        db.session.commit()
        bid = b.id
    with pytest.raises(BookingError) as exc:
        _approve(app, bid, users["admin"])
    assert "maintenance" in str(exc.value)


def test_maintenance_booking_rejected_via_ui(client, users, app):
    """POSTing the booking form for a maintenance server creates nothing."""
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _server_id(app, "test-maint")
    resp = _create_via_ui(client, sid, utcday(1, 9), utcday(1, 12))
    assert b"maintenance" in resp.data.lower()
    from app.extensions import db
    from app.models import BookingRequest

    with app.app_context():
        assert db.session.query(BookingRequest).count() == 0


def test_maintenance_excluded_from_booking_dropdown(client, users, app):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _server_id(app, "test-srv-1")
    resp = client.get(f"/student/bookings/new/{sid}")
    assert resp.status_code == 200
    assert b"test-maint" not in resp.data


def test_post_server_selection_not_overwritten_by_url(client, users, app):
    """Regression: submitting the form from /new/<srv1> while choosing
    <srv2> must book the CHOSEN server, not the one in the URL."""
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    s1 = _server_id(app, "test-srv-1")
    s2 = _server_id(app, "test-srv-2")
    resp = client.post(
        f"/student/bookings/new/{s1}",
        data={
            "server_id": str(s2),
            "start_time": utcday(1, 9).strftime("%Y-%m-%dT%H:%M"),
            "end_time": utcday(1, 12).strftime("%Y-%m-%dT%H:%M"),
            "purpose": "chose a different server",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    from app.extensions import db
    from app.models import BookingRequest

    with app.app_context():
        booking = db.session.query(BookingRequest).one()
        assert booking.server_id == s2


def test_get_prefills_url_server(client, users, app):
    """GET /new/<id> still preselects the server from the URL."""
    import re

    login(client, "alice@example.edu", STUDENT_PASSWORD)
    s2 = _server_id(app, "test-srv-2")
    resp = client.get(f"/student/bookings/new/{s2}")
    assert resp.status_code == 200
    pattern = re.compile(
        rf'<option[^>]*value="{s2}"[^>]*selected|<option[^>]*selected[^>]*value="{s2}"'
    )
    assert pattern.search(resp.data.decode())


def test_cancel_approved_booking_removes_scheduled_usage_log(client, users, app):
    """UsageLog lifecycle: 'scheduled' rows exist only while the booking is
    approved; cancelling removes them (no fake start/end events exist)."""
    sid = _server_id(app, "test-srv-1")
    bid = _create_pending(app, users["alice"], sid, utcday(1, 9), utcday(1, 12))
    _approve(app, bid, users["admin"])
    from app.extensions import db
    from app.models import UsageLog

    with app.app_context():
        assert db.session.query(UsageLog).filter_by(booking_request_id=bid).count() == 1

    login(client, "alice@example.edu", STUDENT_PASSWORD)
    resp = client.post(f"/student/bookings/{bid}/cancel", follow_redirects=True)
    assert b"Booking cancelled" in resp.data
    with app.app_context():
        assert db.session.query(UsageLog).filter_by(booking_request_id=bid).count() == 0


def test_exclusion_constraint_blocks_direct_overlapping_insert(app, users):
    """Database-level backstop: even bypassing all application logic, two
    overlapping approved rows on one server cannot be committed."""
    sid = _server_id(app, "test-srv-1")
    with app.app_context():
        from app.extensions import db
        from app.models import BookingRequest

        b1 = BookingRequest(student_id=users["alice"], server_id=sid,
                            start_time=utcday(1, 9), end_time=utcday(1, 12),
                            purpose="x", status="approved")
        db.session.add(b1)
        db.session.commit()

    with pytest.raises(IntegrityError):
        with app.app_context():
            from app.extensions import db
            from app.models import BookingRequest

            b2 = BookingRequest(student_id=users["bob"], server_id=sid,
                                start_time=utcday(1, 10), end_time=utcday(1, 11),
                                purpose="x", status="approved")
            db.session.add(b2)
            db.session.commit()


def test_concurrent_approvals_exactly_one_wins(app, users):
    """Two threads approve the same server's overlapping windows simultaneously.
    Row locking + the exclusion constraint must let exactly one succeed."""
    sid = _server_id(app, "test-srv-1")
    b1 = _create_pending(app, users["alice"], sid, utcday(1, 9), utcday(1, 12))
    b2 = _create_pending(app, users["bob"], sid, utcday(1, 9), utcday(1, 12))

    results = {}

    def worker(name, booking_id):
        # Each thread pushes its own app context; SQLAlchemy hands each
        # context its own connection from the pool.
        try:
            with app.app_context():
                booking_service.approve_request(booking_id, users["admin"], "race")
            results[name] = "approved"
        except BookingError:
            results[name] = "rejected-conflict"
        except Exception as exc:  # unexpected: record for assertion
            results[name] = f"error:{type(exc).__name__}"

    import threading

    t1 = threading.Thread(target=worker, args=("b1", b1))
    t2 = threading.Thread(target=worker, args=("b2", b2))
    t1.start(); t2.start(); t1.join(); t2.join()

    assert set(results.values()) == {"approved", "rejected-conflict"}, results


# ------------------------------------------------------------- status actions
def test_student_can_cancel_pending_booking(client, users, app):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _server_id(app, "test-srv-1")
    bid = _create_pending(app, users["alice"], sid, utcday(1, 9), utcday(1, 12))
    resp = client.post(f"/student/bookings/{bid}/cancel", follow_redirects=True)
    assert b"Booking cancelled" in resp.data


def test_cannot_approve_non_pending(app, users):
    sid = _server_id(app, "test-srv-1")
    bid = _create_pending(app, users["alice"], sid, utcday(1, 9), utcday(1, 12))
    _approve(app, bid, users["admin"])
    with pytest.raises(BookingError):
        _approve(app, bid, users["admin"])
