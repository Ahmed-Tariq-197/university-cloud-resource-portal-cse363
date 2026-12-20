"""S3Storage behaviour tests with a MOCKED boto3 client.

These validate application-side error handling and API parameters only.
They are explicitly NOT evidence of real S3 integration (no AWS call is
made); the real T4 demo still has to run in the Learner Lab.
"""
import io
from unittest import mock

import pytest
from botocore.exceptions import BotoCoreError, ClientError

from app.services.s3_service import StorageError, get_backend
from tests.conftest import TestConfig, STUDENT_PASSWORD, login, utcday


class S3TestConfig(TestConfig):
    STORAGE_BACKEND = "s3"
    S3_BUCKET = "test-bucket"
    S3_REGION = "us-east-1"


def _client_error(code="AccessDenied", operation="PutObject"):
    return ClientError({"Error": {"Code": code, "Message": "mocked"}}, operation)


@pytest.fixture()
def s3_app():
    from app import create_app

    return create_app(S3TestConfig)


@pytest.fixture()
def s3_client(s3_app):
    return s3_app.test_client()


def _mocked(m, exc=None, ret=None):
    client = mock.MagicMock()
    if exc is not None:
        client.put_object.side_effect = exc
        client.get_object.side_effect = exc
        client.generate_presigned_url.side_effect = exc
    if ret is not None:
        client.generate_presigned_url.return_value = ret
    m.return_value = client
    return client


# ------------------------------------------------------------------ unit level
def test_store_sends_aes256_and_configured_bucket(s3_app):
    with s3_app.app_context(), mock.patch("boto3.client") as mk:
        client = _mocked(mk)
        get_backend().store(io.BytesIO(b"data"), "attachments/x.pdf", "application/pdf")
        kwargs = client.put_object.call_args.kwargs
        assert kwargs["ServerSideEncryption"] == "AES256"
        assert kwargs["Bucket"] == "test-bucket"
        assert kwargs["Key"] == "attachments/x.pdf"


def test_store_client_error_becomes_safe_storage_error(s3_app):
    with s3_app.app_context(), mock.patch("boto3.client") as mk:
        _mocked(mk, exc=_client_error())
        with pytest.raises(StorageError) as exc:
            get_backend().store(io.BytesIO(b"data"), "attachments/x.pdf", "application/pdf")
        assert "temporarily unavailable" in str(exc.value)
        # The user-safe message must not contain internal exception details.
        assert "AccessDenied" not in str(exc.value)


def test_missing_object_reports_no_longer_available(s3_app):
    with s3_app.app_context(), mock.patch("boto3.client") as mk:
        _mocked(mk, exc=_client_error(code="NoSuchKey", operation="GetObject"))
        with pytest.raises(StorageError) as exc:
            get_backend().retrieve_stream("attachments/gone.pdf")
        assert "no longer available" in str(exc.value)


def test_presign_boto_core_error_is_storage_error(s3_app):
    with s3_app.app_context(), mock.patch("boto3.client") as mk:
        _mocked(mk, exc=BotoCoreError())
        with pytest.raises(StorageError):
            get_backend().download_url("attachments/x.pdf")


def test_empty_bucket_guard_in_get_backend(s3_app):
    with s3_app.app_context():
        s3_app.config["S3_BUCKET"] = ""
        with pytest.raises(StorageError) as exc:
            get_backend()
        assert "misconfigured" in str(exc.value)


# ----------------------------------------------------------------- route level
def _post_with_attachment(client, sid, data=b"pdf bytes"):
    return client.post(
        f"/student/bookings/new/{sid}",
        data={
            "server_id": str(sid),
            "start_time": utcday(1, 9).strftime("%Y-%m-%dT%H:%M"),
            "end_time": utcday(1, 12).strftime("%Y-%m-%dT%H:%M"),
            "purpose": "s3 upload path",
            "attachment": (io.BytesIO(data), "requirements.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )


def _srv1_id(app):
    from app.extensions import db
    from app.models import Server

    with app.app_context():
        return db.session.query(Server).filter_by(name="test-srv-1").one().id


def test_s3_upload_failure_creates_no_orphan_booking(s3_app, s3_client, users, app):
    """Regression: storage failure must NOT leave an attachmentless booking
    committed in PostgreSQL (the old order created the booking first)."""
    login(s3_client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _srv1_id(app)
    with mock.patch("boto3.client") as mk:
        _mocked(mk, exc=_client_error())
        resp = _post_with_attachment(s3_client, sid)
    assert b"temporarily unavailable" in resp.data
    from app.extensions import db
    from app.models import Attachment, BookingRequest

    with app.app_context():
        assert db.session.query(BookingRequest).count() == 0
        assert db.session.query(Attachment).count() == 0


def test_s3_successful_upload_persists_metadata(s3_app, s3_client, users, app):
    login(s3_client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _srv1_id(app)
    with mock.patch("boto3.client") as mk:
        _mocked(mk)
        resp = _post_with_attachment(s3_client, sid)
    assert b"Booking request and attachment submitted" in resp.data
    from app.extensions import db
    from app.models import Attachment

    with app.app_context():
        att = db.session.query(Attachment).one()
        assert att.storage_key.startswith("attachments/")
        assert att.file_size == len(b"pdf bytes")


def test_booking_error_triggers_object_cleanup(s3_app, s3_client, users, app):
    """If the booking cannot be created AFTER a successful upload (here:
    end before start), the stored object is deleted — no orphaned S3 bytes."""
    login(s3_client, "alice@example.edu", STUDENT_PASSWORD)
    sid = _srv1_id(app)
    with mock.patch("boto3.client") as mk:
        client = _mocked(mk)
        resp = s3_client.post(
            f"/student/bookings/new/{sid}",
            data={
                "server_id": str(sid),
                "start_time": utcday(1, 12).strftime("%Y-%m-%dT%H:%M"),
                "end_time": utcday(1, 9).strftime("%Y-%m-%dT%H:%M"),
                "purpose": "cleanup path",
                "attachment": (io.BytesIO(b"pdf bytes"), "requirements.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
    assert b"end time must be later" in resp.data.lower()
    # The uploaded object must be compensated-away, not orphaned in the bucket.
    assert client.delete_object.called
    from app.extensions import db
    from app.models import Attachment, BookingRequest

    with app.app_context():
        assert db.session.query(BookingRequest).count() == 0
        assert db.session.query(Attachment).count() == 0
