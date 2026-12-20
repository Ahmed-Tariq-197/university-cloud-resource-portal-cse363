"""Student activity classification, dynamic dashboard statistics, filtering,
pagination, and admin booking search/date-range tests."""
from tests.conftest import ADMIN_PASSWORD, login, utcday


def _srv_id(app, name="test-srv-1"):
    from app.extensions import db
    from app.models import Server

    with app.app_context():
        return db.session.query(Server).filter_by(name=name).one().id


def test_activity_classifications_and_dynamic_stats(client, users, app):
    from app.services import booking_service, user_service

    # Baseline: 2 students (alice, bob), 0 bookings, 1 admin excluded
    with app.app_context():
        stats = user_service.get_student_activity_stats()
        assert stats == {
            "total_students": 2,
            "active_students": 2,
            "inactive_students": 0,
            "students_who_booked": 0,
            "students_never_booked": 2,
            "students_with_pending": 0,
            "students_with_approved": 0,
            "students_with_rejected": 0,
        }

        s1 = _srv_id(app, "test-srv-1")
        s2 = _srv_id(app, "test-srv-2")

        # Alice gets 1 pending + 1 approved + 1 rejected; Bob stays Never Booked initially
        b_pend = booking_service.create_request(users["alice"], s1, utcday(1, 9), utcday(1, 11), "pend")
        b_appr = booking_service.create_request(users["alice"], s1, utcday(2, 9), utcday(2, 11), "appr")
        booking_service.approve_request(b_appr.id, users["admin"], "ok")
        b_rej = booking_service.create_request(users["alice"], s2, utcday(3, 9), utcday(3, 11), "rej")
        booking_service.reject_request(b_rej.id, users["admin"], "busy")

        stats2 = user_service.get_student_activity_stats()
        assert stats2["total_students"] == 2
        assert stats2["students_who_booked"] == 1
        assert stats2["students_never_booked"] == 1
        assert stats2["students_with_pending"] == 1
        assert stats2["students_with_approved"] == 1
        assert stats2["students_with_rejected"] == 1

        # Bob submits a booking that is rejected -> Bob is NOT Never Booked
        b_bob_rej = booking_service.create_request(users["bob"], s2, utcday(4, 9), utcday(4, 11), "bob rej")
        booking_service.reject_request(b_bob_rej.id, users["admin"], "no")

        user_service.set_student_active(users["bob"], False)
        stats3 = user_service.get_student_activity_stats()
        assert stats3["students_who_booked"] == 2
        assert stats3["students_never_booked"] == 0
        assert stats3["inactive_students"] == 1
        assert stats3["active_students"] == 1
        assert stats3["students_with_rejected"] == 2

        res = user_service.list_students_with_activity()
        by_id = {r.user.id: r for r in res.items}
        assert users["admin"] not in by_id
        assert by_id[users["alice"]].total_bookings == 3
        assert by_id[users["alice"]].pending_bookings == 1
        assert by_id[users["alice"]].approved_bookings == 1
        assert by_id[users["alice"]].rejected_bookings == 1
        assert set(by_id[users["alice"]].categories) == {"has_pending", "has_approved", "has_rejected"}
        assert set(by_id[users["bob"]].categories) == {"has_rejected", "no_approval"}
        assert by_id[users["bob"]].never_booked is False
        assert b_pend.id > 0


def test_admin_users_search_filters_and_pagination(client, users, app):
    from app.services import booking_service, user_service

    with app.app_context():
        s1 = _srv_id(app, "test-srv-1")
        booking_service.create_request(users["alice"], s1, utcday(1, 9), utcday(1, 11), "alice pend")
        user_service.set_student_active(users["bob"], False)
        # Create 10 extra students so pagination (>10 total) triggers
        for i in range(10):
            user_service.create_student(f"Extra Student {i:02d}", f"extra{i:02d}@example.edu")

    login(client, "admin@example.edu", ADMIN_PASSWORD)

    # Search by name/email excludes admin
    r_search = client.get("/admin/users?q=alice")
    assert b"alice@example.edu" in r_search.data
    assert b"bob@example.edu" not in r_search.data
    assert b"admin@example.edu" not in r_search.data

    # Filter inactive
    r_inact = client.get("/admin/users?account_status=inactive")
    assert b"bob@example.edu" in r_inact.data
    assert b"alice@example.edu" not in r_inact.data

    # Filter never_booked (bob + 10 extra students = 11 -> bob is on page 2; alice excluded)
    r_never_p1 = client.get("/admin/users?activity=never_booked&page=1")
    r_never_p2 = client.get("/admin/users?activity=never_booked&page=2")
    assert b"extra09@example.edu" in r_never_p1.data
    assert b"bob@example.edu" in r_never_p2.data
    assert b"alice@example.edu" not in r_never_p1.data
    assert b"alice@example.edu" not in r_never_p2.data

    # Filter has_pending / no_approval
    r_pend = client.get("/admin/users?activity=has_pending")
    assert b"alice@example.edu" in r_pend.data
    assert b"bob@example.edu" not in r_pend.data

    # Pagination page 1 & page 2 (12 students total -> 10 on p1, 2 on p2)
    r_p1 = client.get("/admin/users?page=1")
    r_p2 = client.get("/admin/users?page=2")
    assert r_p1.status_code == 200
    assert r_p2.status_code == 200
    assert b"alice@example.edu" in r_p2.data


def test_admin_bookings_search_and_date_filters(client, users, app):
    from app.services import booking_service

    with app.app_context():
        s1 = _srv_id(app, "test-srv-1")
        s2 = _srv_id(app, "test-srv-2")
        b1 = booking_service.create_request(users["alice"], s1, utcday(5, 9), utcday(5, 11), "alpha window")
        booking_service.approve_request(b1.id, users["admin"], "ok-alpha")
        booking_service.create_request(users["bob"], s2, utcday(10, 9), utcday(10, 11), "beta window")

    login(client, "admin@example.edu", ADMIN_PASSWORD)

    r_stu = client.get("/admin/bookings?student=alice")
    assert b"alpha window" in r_stu.data
    assert b"beta window" not in r_stu.data
    assert f"/admin/users/{users['alice']}".encode() in r_stu.data

    r_srv = client.get("/admin/bookings?server=test-srv-2")
    assert b"beta window" in r_srv.data
    assert b"alpha window" not in r_srv.data

    # utcday(5) is five days after today's UTC midnight; utcday(10) is ten.
    alpha_day = utcday(5, 9).strftime("%Y-%m-%d")
    r_date = client.get(f"/admin/bookings?date_from={alpha_day}&date_to={alpha_day}")
    assert b"alpha window" in r_date.data
    assert b"beta window" not in r_date.data

    # Invalid date_from and extreme date_to=9999-12-31 must return 200 with safe validation warnings
    r_bad_from = client.get("/admin/bookings?date_from=not-a-date")
    assert r_bad_from.status_code == 200
    assert b"Invalid &#39;From&#39; date format" in r_bad_from.data or b"Invalid 'From' date format" in r_bad_from.data

    r_max_to = client.get("/admin/bookings?date_to=9999-12-31")
    assert r_max_to.status_code == 200
    assert b"expected YYYY-MM-DD" in r_max_to.data


def test_admin_dashboard_and_student_detail_render_live_stats_and_history(client, users, app):
    from app.services import booking_service, user_service
    from tests.conftest import STUDENT_PASSWORD

    with app.app_context():
        s1 = _srv_id(app, "test-srv-1")
        b_ok = booking_service.create_request(users["alice"], s1, utcday(6, 9), utcday(6, 11), "Dashboard detail test")
        booking_service.approve_request(b_ok.id, users["admin"], "approved-for-detail")
        user_service.set_student_active(users["bob"], False)
        user_service.create_student("Never Booked Detail", "neverbooked@example.edu")

    login(client, "admin@example.edu", ADMIN_PASSWORD)

    r_dash = client.get("/admin/dashboard")
    assert r_dash.status_code == 200
    html_dash = r_dash.data.decode("utf-8")
    assert "Student Activity Overview" in html_dash
    # 3 students: alice (booked/approved, active), bob (never booked, inactive), Never Booked Detail (never booked, active)
    for card_val, label in [
        ("3", "Total Students"),
        ("2", "Active"),
        ("1", "Inactive"),
        ("1", "Have Booked"),
        ("2", "Never Booked"),
        ("1", "Approved Req"),
    ]:
        assert f'>{card_val}</div><div class="text-muted small">{label}</div>' in html_dash

    # Populated student detail page renders booking history and status events
    r_alice = client.get(f"/admin/users/{users['alice']}")
    assert r_alice.status_code == 200
    html_alice = r_alice.data.decode("utf-8")
    assert "test-srv-1" in html_alice
    assert "approved-for-detail" in html_alice
    assert "pending" in html_alice and "approved" in html_alice

    # Never-booked student detail page renders empty-state message cleanly
    r_bob = client.get(f"/admin/users/{users['bob']}")
    assert r_bob.status_code == 200
    assert b"This student has never submitted a booking request." in r_bob.data
    assert b"No booking activity recorded yet." in r_bob.data
    assert STUDENT_PASSWORD.encode() not in r_alice.data
