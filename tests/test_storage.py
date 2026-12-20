"""Attachment storage tests.

NOTE: these exercise the LOCAL DEVELOPMENT storage adapter (documented
fallback). They are NOT evidence of S3 integration; S3 behaviour is verified
separately against a real bucket when AWS credentials are available
(see docs/TEST_RESULTS.md, T4).
"""
import io

import pytest

from tests.conftest import ADMIN_PASSWORD, STUDENT_PASSWORD, login, utcday


def _server1(app):
    from app.extensions import db
    from app.models import Server

    with app.app_context():
        return db.session.query(Server).filter_by(name="test-srv-1").one().id


def _post_booking_with_file(client, sid, filename, data_bytes):
    return client.post(
        f"/student/bookings/new/{sid}",
        data={
            "server_id": str(sid),
            "start_time": utcday(1, 9).strftime("%Y-%m-%dT%H:%M"),
            "end_time": utcday(1, 12).strftime("%Y-%m-%dT%H:%M"),
            "purpose": "with attachment",
            "attachment": (io.BytesIO(data_bytes), filename),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )


def test_allowed_upload_creates_metadata_and_downloadable_file(client, users, app):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _server1(app)
    resp = _post_booking_with_file(client, sid, "requirements.pdf", b"%PDF-1.4 fake content")
    assert resp.status_code == 200
    assert b"requirements.pdf" in resp.data

    from app.extensions import db
    from app.models import Attachment, BookingRequest

    with app.app_context():
        att = db.session.query(Attachment).one()
        booking_id = att.booking_request_id
        # Key is application-generated, not the uploaded filename.
        assert att.original_filename == "requirements.pdf"
        assert att.storage_key.startswith("attachments/")
        assert "requirements" not in att.storage_key
        assert att.file_size == len(b"%PDF-1.4 fake content")

    dl = client.get(f"/student/bookings/{booking_id}/attachment/{att.id}/download")
    assert dl.status_code == 200
    assert dl.data == b"%PDF-1.4 fake content"


def test_disallowed_extension_rejected(client, users, app):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _server1(app)
    resp = _post_booking_with_file(client, sid, "payload.exe", b"MZ...")
    assert b"allowed types" in resp.data.lower()

    from app.extensions import db
    from app.models import Attachment

    with app.app_context():
        assert db.session.query(Attachment).count() == 0


def test_oversized_upload_rejected(client, users, app):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _server1(app)
    big = b"x" * (6 * 1024 * 1024)
    resp = _post_booking_with_file(client, sid, "notes.txt", big)
    # Either app-level rejection or Flask 413 for the whole request.
    assert resp.status_code == 413 or b"exceeds the maximum size" in resp.data


def test_other_student_cannot_download_attachment(client, users, app):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _server1(app)
    _post_booking_with_file(client, sid, "secret.pdf", b"%PDF secret")
    client.post("/logout")

    from app.extensions import db
    from app.models import Attachment, BookingRequest

    with app.app_context():
        att = db.session.query(Attachment).one()
        booking = db.session.get(BookingRequest, att.booking_request_id)
        att_id, booking_id = att.id, booking.id

    login(client, "bob@example.edu", STUDENT_PASSWORD)
    resp = client.get(f"/student/bookings/{booking_id}/attachment/{att_id}/download")
    assert resp.status_code == 404


def test_admin_can_download_attachment(client, users, app):
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _server1(app)
    _post_booking_with_file(client, sid, "req.pdf", b"%PDF admin-visible")
    client.post("/logout")

    from app.extensions import db
    from app.models import Attachment

    with app.app_context():
        att = db.session.query(Attachment).one()
        att_id, booking_id = att.id, att.booking_request_id

    login(client, "admin@example.edu", ADMIN_PASSWORD)
    resp = client.get(f"/admin/bookings/{booking_id}/attachment/{att_id}/download")
    assert resp.status_code == 200
    assert resp.data == b"%PDF admin-visible"


def test_local_missing_file_download_shows_safe_error(client, users, app):
    """If the stored bytes disappear behind the metadata row, the user gets
    a flashed error page, not a raw stack trace or 500."""
    login(client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _server1(app)
    _post_booking_with_file(client, sid, "ok.pdf", b"%PDF ok")

    from app.extensions import db
    from app.models import Attachment
    from app.services.s3_service import get_backend

    with app.app_context():
        att = db.session.query(Attachment).one()
        att_id, booking_id = att.id, att.booking_request_id
        get_backend().delete(att.storage_key)

    resp = client.get(
        f"/student/bookings/{booking_id}/attachment/{att_id}/download",
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"temporarily unavailable" in resp.data


def test_local_storage_rejects_traversal_keys(app):
    from app.services.s3_service import LocalStorage, UnsafeUpload

    with app.app_context():
        with pytest.raises(UnsafeUpload):
            LocalStorage()._resolve("../../etc/passwd")
