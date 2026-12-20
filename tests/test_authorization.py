"""Student data isolation and admin-only capabilities."""
from tests.conftest import ADMIN_PASSWORD, STUDENT_PASSWORD, login, utcday


def _make_booking(app, student_id, server_id):
    from app.services import booking_service

    with app.app_context():
        return booking_service.create_request(
            student_id, server_id, utcday(1, 9), utcday(1, 12), "private purpose"
        ).id


def _server1(app):
    from app.extensions import db
    from app.models import Server

    with app.app_context():
        return db.session.query(Server).filter_by(name="test-srv-1").one().id


def test_student_cannot_view_another_students_booking(client, users, app):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    bob_booking = _make_booking(app, users["bob"], _server1(app))
    resp = client.get(f"/student/bookings/{bob_booking}")
    # Not found (not "forbidden"): existence of others' records is not disclosed.
    assert resp.status_code == 404
    assert b"private purpose" not in resp.data


def test_student_history_only_shows_own_bookings(client, users, app):
    sid = _server1(app)
    _make_booking(app, users["bob"], sid)
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    resp = client.get("/student/bookings")
    assert resp.status_code == 200
    assert b"private purpose" not in resp.data


def test_student_cannot_cancel_another_students_booking(client, users, app):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    bob_booking = _make_booking(app, users["bob"], _server1(app))
    resp = client.post(f"/student/bookings/{bob_booking}/cancel")
    assert resp.status_code == 404
    from app.extensions import db
    from app.models import BookingRequest

    with app.app_context():
        assert db.session.get(BookingRequest, bob_booking).status == "pending"


def test_student_cannot_use_admin_approval_route(client, users, app):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    bid = _make_booking(app, users["alice"], _server1(app))
    resp = client.post(f"/admin/bookings/{bid}/approve", data={"note": "self-approve"})
    assert resp.status_code == 403
    from app.extensions import db
    from app.models import BookingRequest

    with app.app_context():
        assert db.session.get(BookingRequest, bid).status == "pending"


def test_admin_can_approve_via_route(client, users, app):
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    bid = _make_booking(app, users["alice"], _server1(app))
    resp = client.post(f"/admin/bookings/{bid}/approve", data={"note": "fine"}, follow_redirects=True)
    assert resp.status_code == 200
    from app.extensions import db
    from app.models import BookingRequest

    with app.app_context():
        assert db.session.get(BookingRequest, bid).status == "approved"


def test_admin_rejection_requires_reason(client, users, app):
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    bid = _make_booking(app, users["alice"], _server1(app))
    resp = client.post(f"/admin/bookings/{bid}/reject", data={"note": ""}, follow_redirects=True)
    assert b"rejection reason is required" in resp.data.lower()
    from app.extensions import db
    from app.models import BookingRequest

    with app.app_context():
        assert db.session.get(BookingRequest, bid).status == "pending"


def test_admin_server_crud(client, users, app):
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    # Create
    resp = client.post("/admin/servers", data={
        "name": "new-node", "cpu_cores": 2, "ram_gb": 8, "storage_gb": 100,
        "operating_system": "Ubuntu 24.04", "description": "added by admin",
        "status": "available",
    }, follow_redirects=True)
    assert b"new-node" in resp.data
    # Edit status
    from app.extensions import db
    from app.models import Server

    with app.app_context():
        srv = db.session.query(Server).filter_by(name="new-node").one()
        srv_id = srv.id
    resp = client.post(f"/admin/servers/{srv_id}/edit", data={
        "name": "new-node", "cpu_cores": 2, "ram_gb": 8, "storage_gb": 100,
        "operating_system": "Ubuntu 24.04", "description": "updated",
        "status": "maintenance",
    }, follow_redirects=True)
    assert b"Server updated" in resp.data
    # Delete (safe: no bookings reference it)
    resp = client.post(f"/admin/servers/{srv_id}/delete", follow_redirects=True)
    assert b"Server deleted" in resp.data
    with app.app_context():
        assert db.session.get(Server, srv_id) is None


def test_delete_server_with_active_booking_refused(client, users, app):
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    sid = _server1(app)
    _make_booking(app, users["alice"], sid)
    resp = client.post(f"/admin/servers/{sid}/delete", follow_redirects=True)
    assert b"Cannot delete" in resp.data
    from app.extensions import db
    from app.models import Server

    with app.app_context():
        assert db.session.get(Server, sid) is not None
