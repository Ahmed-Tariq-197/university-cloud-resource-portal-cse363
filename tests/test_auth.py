"""Authentication and role-enforcement tests (security requirements, T6 app-level)."""
from tests.conftest import ADMIN_PASSWORD, STUDENT_PASSWORD, login


def test_login_wrong_password_rejected(client, users):
    resp = login(client, "admin@example.edu", "wrong-password")
    assert resp.status_code == 401
    assert b"Invalid email or password" in resp.data


def test_login_unknown_email_rejected(client, users):
    resp = login(client, "nobody@example.edu", STUDENT_PASSWORD)
    assert resp.status_code == 401
    # Same message as wrong password: no user enumeration.
    assert b"Invalid email or password" in resp.data


def test_admin_login_reaches_admin_dashboard(client, users):
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    resp = client.get("/admin/dashboard")
    assert resp.status_code == 200
    assert b"Administrator Dashboard" in resp.data


def test_student_login_reaches_student_dashboard(client, users):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    resp = client.get("/student/dashboard")
    assert resp.status_code == 200
    assert b"Student Dashboard" in resp.data


def test_anonymous_cannot_reach_dashboards(client, users):
    assert client.get("/student/dashboard").status_code in (302, 401)
    assert client.get("/admin/dashboard").status_code in (302, 401)


def test_student_cannot_reach_admin_routes_by_url(client, users):
    """A student editing the URL must NOT gain admin permissions."""
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    for url in ["/admin/dashboard", "/admin/bookings", "/admin/servers"]:
        resp = client.get(url)
        assert resp.status_code == 403, url
    # And a POST admin action is equally blocked.
    resp = client.post("/admin/bookings/1/approve", data={"note": "hack"})
    assert resp.status_code == 403


def test_logout_requires_post_and_ends_session(client, users):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    # GET logout must not be accepted (CSRF-safe logout is POST-only).
    assert client.get("/logout").status_code == 405
    client.post("/logout")
    assert client.get("/student/dashboard").status_code in (302, 401)


def test_passwords_are_hashed_not_plaintext(app, client, users):
    from app.extensions import db
    from app.models import User

    with app.app_context():
        user = User.query.filter_by(email="alice@example.edu").one()
        assert user.password_hash != STUDENT_PASSWORD
        assert not user.password_hash.startswith(STUDENT_PASSWORD)
        assert user.check_password(STUDENT_PASSWORD)
