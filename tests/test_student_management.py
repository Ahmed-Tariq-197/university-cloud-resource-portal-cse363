"""Student management, one-time temporary password, first-login enforcement,
account activation/deactivation, and security regression tests."""
import logging
import re

from tests.conftest import ADMIN_PASSWORD, STUDENT_PASSWORD, login


def _extract_temp_password(html: str) -> str:
    m = re.search(
        r'class="p-2 bg-white border rounded font-monospace user-select-all">\s*([^\s<]+)\s*</div>',
        html,
    )
    assert m is not None, "Temporary password box not found in response HTML"
    return m.group(1)


def _user_by_email(app, email: str):
    from app.models import User

    with app.app_context():
        return User.query.filter_by(email=email).first()


# ------------------------------------------------ Access control & validation
def test_admin_can_access_admin_users(client, users):
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    resp = client.get("/admin/users")
    assert resp.status_code == 200
    assert b"Student Management" in resp.data


def test_anonymous_cannot_access_admin_users(client, users):
    for url in ("/admin/users", f"/admin/users/{users['alice']}"):
        resp = client.get(url)
        assert resp.status_code in (302, 401)
    resp_post = client.post(f"/admin/users/{users['alice']}/deactivate")
    assert resp_post.status_code in (302, 401)


def test_student_cannot_access_admin_users_or_mutate_status(client, users):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    assert client.get("/admin/users").status_code == 403
    assert client.get(f"/admin/users/{users['bob']}").status_code == 403
    assert client.post("/admin/users", data={"name": "Evil", "email": "evil@example.edu"}).status_code == 403
    assert client.post(f"/admin/users/{users['bob']}/deactivate").status_code == 403
    assert client.post(f"/admin/users/{users['alice']}/activate").status_code == 403


def test_create_student_validation_and_duplicate_email(client, users, app):
    login(client, "admin@example.edu", ADMIN_PASSWORD)

    # Missing fields
    resp = client.post("/admin/users", data={"name": "", "email": ""}, follow_redirects=True)
    assert b"Please correct the highlighted student fields" in resp.data

    # Invalid email
    resp = client.post("/admin/users", data={"name": "Bad Email", "email": "not-an-email"}, follow_redirects=True)
    assert b"Please correct the highlighted student fields" in resp.data

    # Duplicate email (case-insensitive)
    resp = client.post("/admin/users", data={"name": "Alice Dup", "email": "ALICE@EXAMPLE.EDU"}, follow_redirects=True)
    assert b"already exists" in resp.data

    from app.extensions import db
    from app.models import User

    with app.app_context():
        assert db.session.query(User).filter_by(email="alice@example.edu").count() == 1


# ----------------------------------------- Creation, hashing, one-time temp pw
def test_create_student_assigns_student_role_hashes_pw_and_shows_temp_pw_once(client, users, app, caplog):
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    with caplog.at_level(logging.INFO):
        resp = client.post(
            "/admin/users",
            data={
                "name": "Dana Student",
                "email": "  Dana@Student.EDU ",
                "role": "admin",  # attempt privilege escalation; must be ignored
            },
        )
    assert resp.status_code == 200
    temp_pw = _extract_temp_password(resp.data.decode("utf-8"))
    assert len(temp_pw) >= 12

    # Never logged in plaintext
    assert temp_pw not in caplog.text

    # Stored as hash with student role and must_change_password=True
    with app.app_context():
        from app.models import User

        stu = User.query.filter_by(email="dana@student.edu").one()
        assert stu.role == "student"
        assert stu.is_active is True
        assert stu.must_change_password is True
        assert stu.password_hash != temp_pw
        assert temp_pw not in stu.password_hash
        assert stu.check_password(temp_pw)
        stu_id = stu.id

    # Never shown again on subsequent GETs
    resp_list = client.get("/admin/users")
    assert temp_pw.encode() not in resp_list.data
    resp_detail = client.get(f"/admin/users/{stu_id}")
    assert resp_detail.status_code == 200
    assert temp_pw.encode() not in resp_detail.data


# --------------------------------------------- First-login forced password flow
def test_new_student_must_change_password_before_portal_access(client, users, app):
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    resp = client.post("/admin/users", data={"name": "New Student", "email": "new@student.edu"})
    temp_pw = _extract_temp_password(resp.data.decode("utf-8"))
    client.post("/logout")

    # First login redirects to /change-password
    r_login = client.post("/login", data={"email": "new@student.edu", "password": temp_pw}, follow_redirects=False)
    assert r_login.status_code == 302
    assert "/change-password" in r_login.headers["Location"]

    # Direct navigation to student routes is blocked until password is changed
    for blocked in ("/", "/student/dashboard", "/student/servers", "/student/bookings"):
        r_blk = client.get(blocked, follow_redirects=False)
        assert r_blk.status_code == 302
        assert "/change-password" in r_blk.headers["Location"]

    # Wrong current password rejected
    r_wrong = client.post(
        "/change-password",
        data={
            "current_password": "wrong-temp-password",
            "new_password": "NewPassword2026",
            "confirm_password": "NewPassword2026",
        },
    )
    assert r_wrong.status_code == 401
    assert b"Current password is incorrect" in r_wrong.data

    # Weak passwords rejected (too short / missing digit / missing letter / same as temp)
    for weak in ("short1", "onlyletters", "123456789", temp_pw):
        r_weak = client.post(
            "/change-password",
            data={
                "current_password": temp_pw,
                "new_password": weak,
                "confirm_password": weak,
            },
        )
        assert r_weak.status_code in (200, 400)
        assert _user_by_email(app, "new@student.edu").must_change_password is True

    # Password confirmation mismatch rejected
    r_mismatch = client.post(
        "/change-password",
        data={
            "current_password": temp_pw,
            "new_password": "StrongStudent2026!",
            "confirm_password": "DifferentPassword2026!",
        },
    )
    assert r_mismatch.status_code == 200
    assert b"New password and confirmation must match" in r_mismatch.data
    assert _user_by_email(app, "new@student.edu").must_change_password is True

    # POST to student booking creation and admin routes blocked while must_change_password=True
    from tests.conftest import utcday

    r_post_stu = client.post(
        "/student/bookings/new/1",
        data={
            "server_id": "1",
            "start_time": utcday(2, 9).strftime("%Y-%m-%dT%H:%M"),
            "end_time": utcday(2, 11).strftime("%Y-%m-%dT%H:%M"),
            "purpose": "Bypass attempt",
        },
        follow_redirects=False,
    )
    assert r_post_stu.status_code == 302
    assert "/change-password" in r_post_stu.headers["Location"]

    r_post_adm = client.post(
        "/admin/users",
        data={"name": "Bypass Admin", "email": "bypass@example.edu"},
        follow_redirects=False,
    )
    assert r_post_adm.status_code == 302
    assert "/change-password" in r_post_adm.headers["Location"]

    # Valid password change succeeds and unlocks student portal
    r_ok = client.post(
        "/change-password",
        data={
            "current_password": temp_pw,
            "new_password": "StrongStudent2026!",
            "confirm_password": "StrongStudent2026!",
        },
        follow_redirects=False,
    )
    assert r_ok.status_code == 302
    assert "/student/dashboard" in r_ok.headers["Location"]

    stu = _user_by_email(app, "new@student.edu")
    assert stu.must_change_password is False
    assert stu.check_password("StrongStudent2026!")

    # Re-login with new password lands directly on student dashboard
    client.post("/logout")
    r_old = client.post("/login", data={"email": "new@student.edu", "password": temp_pw})
    assert r_old.status_code == 401
    r_new = client.post("/login", data={"email": "new@student.edu", "password": "StrongStudent2026!"}, follow_redirects=False)
    assert r_new.status_code == 302
    assert "/student/dashboard" in r_new.headers["Location"]


def test_existing_students_not_forced_to_change_password(client, users):
    r = client.post("/login", data={"email": "alice@example.edu", "password": STUDENT_PASSWORD}, follow_redirects=False)
    assert r.status_code == 302
    assert "/student/dashboard" in r.headers["Location"]


# ----------------------------------------- Account deactivation & reactivation
def test_deactivate_and_reactivate_student_preserves_data(client, users, app):
    from app.extensions import db
    from app.models import Attachment, BookingRequest, Server, UsageLog
    from app.services import booking_service
    from tests.conftest import utcday

    with app.app_context():
        srv = db.session.query(Server).filter_by(name="test-srv-1").one()
        bk = booking_service.create_request(users["alice"], srv.id, utcday(2, 9), utcday(2, 12), "keep me")
        booking_service.approve_request(bk.id, users["admin"], "ok")
        db.session.add(
            Attachment(
                booking_request_id=bk.id,
                uploaded_by=users["alice"],
                original_filename="keep.pdf",
                storage_key="attachments/keep.pdf",
                content_type="application/pdf",
                file_size=123,
            )
        )
        db.session.commit()
        bk_id = bk.id

    login(client, "admin@example.edu", ADMIN_PASSWORD)
    resp = client.post(f"/admin/users/{users['alice']}/deactivate", follow_redirects=True)
    assert resp.status_code == 200
    assert b"deactivated" in resp.data

    # Booking, usage log, and attachment remain intact
    with app.app_context():
        assert db.session.get(BookingRequest, bk_id) is not None
        assert db.session.query(UsageLog).filter_by(booking_request_id=bk_id).count() == 1
        assert db.session.query(Attachment).filter_by(booking_request_id=bk_id).count() == 1

    # Inactive student cannot log in
    client.post("/logout")
    r_inact = client.post("/login", data={"email": "alice@example.edu", "password": STUDENT_PASSWORD})
    assert r_inact.status_code == 403
    assert b"deactivated" in r_inact.data
    assert client.get("/student/dashboard").status_code in (302, 401)

    # Reactivate student
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    r_act = client.post(f"/admin/users/{users['alice']}/activate", follow_redirects=True)
    assert b"reactivated" in r_act.data
    client.post("/logout")

    r_ok = client.post("/login", data={"email": "alice@example.edu", "password": STUDENT_PASSWORD}, follow_redirects=False)
    assert r_ok.status_code == 302
    assert "/student/dashboard" in r_ok.headers["Location"]


def test_admin_must_change_password_blocks_admin_posts(client, users, app):
    from app.extensions import db
    from app.models import User

    with app.app_context():
        adm = db.session.get(User, users["admin"])
        adm.must_change_password = True
        db.session.commit()

    r_login = client.post("/login", data={"email": "admin@example.edu", "password": ADMIN_PASSWORD}, follow_redirects=False)
    assert r_login.status_code == 302
    assert "/change-password" in r_login.headers["Location"]

    r_post = client.post("/admin/users", data={"name": "X", "email": "x@example.edu"}, follow_redirects=False)
    assert r_post.status_code == 302
    assert "/change-password" in r_post.headers["Location"]

    with app.app_context():
        assert db.session.query(User).filter_by(email="x@example.edu").count() == 0


def test_inactive_existing_session_is_blocked(client, users, app):
    from app.extensions import db
    from app.models import BookingRequest, Server
    from app.services import user_service
    from tests.conftest import utcday

    login(client, "alice@example.edu", STUDENT_PASSWORD)
    assert client.get("/student/dashboard").status_code == 200

    with app.app_context():
        srv_id = db.session.query(Server).filter_by(name="test-srv-1").one().id
        user_service.set_student_active(users["alice"], False)

    # Both GET and POST with pre-existing session are evicted to /login and create no data
    r_get = client.get("/student/dashboard", follow_redirects=False)
    assert r_get.status_code == 302
    assert "/login" in r_get.headers["Location"]

    # After eviction, user is logged out (no active session remains)
    assert client.get("/change-password", follow_redirects=False).status_code in (302, 401)
    assert client.post(
        f"/student/bookings/new/{srv_id}",
        data={
            "server_id": str(srv_id),
            "start_time": utcday(3, 9).strftime("%Y-%m-%dT%H:%M"),
            "end_time": utcday(3, 11).strftime("%Y-%m-%dT%H:%M"),
            "purpose": "Deactivated POST",
        },
        follow_redirects=False,
    ).status_code in (302, 401)
    with app.app_context():
        assert db.session.query(BookingRequest).filter_by(student_id=users["alice"]).count() == 0


def test_inactive_user_with_must_change_password_rejected_before_password_flow(client, users, app):
    from app.services import user_service

    login(client, "admin@example.edu", ADMIN_PASSWORD)
    resp = client.post("/admin/users", data={"name": "Temp Inact", "email": "tempinact@student.edu"})
    temp_pw = _extract_temp_password(resp.data.decode("utf-8"))
    client.post("/logout")

    # Log in once so student has an authenticated session at /change-password
    r1 = client.post("/login", data={"email": "tempinact@student.edu", "password": temp_pw}, follow_redirects=False)
    assert r1.status_code == 302 and "/change-password" in r1.headers["Location"]

    stu = _user_by_email(app, "tempinact@student.edu")
    with app.app_context():
        user_service.set_student_active(stu.id, False)

    # Existing session on /change-password is logged out to /login (not allowed to change pw)
    r_evict = client.get("/change-password", follow_redirects=False)
    assert r_evict.status_code == 302
    assert "/login" in r_evict.headers["Location"]

    # Fresh login is also blocked with 403
    r_login = client.post("/login", data={"email": "tempinact@student.edu", "password": temp_pw})
    assert r_login.status_code == 403
    assert b"deactivated" in r_login.data


def test_admin_account_excluded_from_student_management(client, users, app):
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    assert client.get(f"/admin/users/{users['admin']}").status_code == 404
    resp = client.post(f"/admin/users/{users['admin']}/deactivate", follow_redirects=True)
    assert b"Administrator accounts cannot be modified" in resp.data

    with app.app_context():
        from app.extensions import db
        from app.models import User

        assert db.session.get(User, users["admin"]).is_active is True


# ----------------------------------------------------------- CSRF enforcement
def test_student_management_and_password_routes_enforce_csrf(app, users):
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        c = app.test_client()
        login(c, "admin@example.edu", ADMIN_PASSWORD)
        assert c.post("/admin/users", data={"name": "No CSRF", "email": "nocsrf@example.edu"}).status_code == 400
        assert c.post(f"/admin/users/{users['alice']}/deactivate").status_code == 400
        assert c.post("/change-password", data={"current_password": "x", "new_password": "y", "confirm_password": "y"}).status_code == 400
    finally:
        app.config["WTF_CSRF_ENABLED"] = False
