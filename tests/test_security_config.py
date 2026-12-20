"""Production-config guards and template-escaping regressions
(audit items D, H, I)."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from tests.conftest import TestConfig


# ------------------------------------------------- SECRET_KEY / S3 startup guards
class _OfflineConfig(TestConfig):
    # Never connected: create_app validates config before any DB access.
    SQLALCHEMY_DATABASE_URI = "postgresql+psycopg2://nobody:nothing@127.0.0.1:1/never_used_test"


class InsecureProdConfig(_OfflineConfig):
    TESTING = False
    SECRET_KEY = "dev-only-insecure-key"


class SecureProdConfig(_OfflineConfig):
    TESTING = False
    SECRET_KEY = "x" * 48


class S3NoBucketConfig(_OfflineConfig):
    STORAGE_BACKEND = "s3"
    S3_BUCKET = ""


def test_insecure_secret_key_blocks_production_startup():
    from app import create_app

    with pytest.raises(RuntimeError) as exc:
        create_app(InsecureProdConfig)
    msg = str(exc.value)
    assert "SECRET_KEY" in msg
    # The guard must never echo the secret value itself.
    assert "dev-only-insecure-key" not in msg


def test_random_secret_key_allowed_in_production():
    from app import create_app

    assert create_app(SecureProdConfig) is not None


def test_testing_context_allows_development_key():
    from app import create_app

    assert create_app(_OfflineConfig) is not None


def test_s3_backend_without_bucket_blocks_startup():
    from app import create_app

    with pytest.raises(RuntimeError) as exc:
        create_app(S3NoBucketConfig)
    assert "S3_BUCKET" in str(exc.value)


# ------------------------------------------------------------- template hygiene
def _server_ns(name):
    return SimpleNamespace(
        id=1, name=name, cpu_cores=4, ram_gb=16, storage_gb=100,
        operating_system="Ubuntu 22.04", status="available",
        updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def test_servers_page_uses_escaped_data_confirm(app):
    """Fix H: the delete-confirmation text is a Jinja-escaped HTML attribute,
    never JS interpolated from the server name."""
    from flask import render_template

    from app.admin.forms import ServerForm

    evil = '"><svg onload=alert(1)>'
    with app.test_request_context("/admin/servers"):
        html = render_template("admin/servers.html", form=ServerForm(), servers=[_server_ns(evil)])
    assert "js-confirm" in html
    assert "data-confirm=" in html
    assert '"><svg' not in html
    assert "<svg onload" not in html
    # Jinja2 escapes " as &#34; and < as &lt; inside the attribute.
    assert "&#34;" in html and "&lt;svg" in html


def test_server_edit_form_renders_csrf_once(app):
    """Fix D: hidden_tag() plus an explicit field loop must not emit a second
    csrf_token input."""
    from flask import render_template

    from app.admin.forms import ServerForm

    with app.test_request_context("/admin/servers/1/edit"):
        app.config["WTF_CSRF_ENABLED"] = True
        try:
            html = render_template(
                "admin/server_edit.html", form=ServerForm(), server=_server_ns("test-srv-1")
            )
        finally:
            app.config["WTF_CSRF_ENABLED"] = False
    assert html.count('name="csrf_token"') == 1
