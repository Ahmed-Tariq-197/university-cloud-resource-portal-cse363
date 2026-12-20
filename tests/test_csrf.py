"""CSRF protection: with the production flag (WTF_CSRF_ENABLED=True),
state-changing requests without a valid token are rejected.

The session test app runs with CSRF disabled for convenience; this test
toggles the flag, which Flask-WTF reads per request.
"""
import re

import pytest


@pytest.fixture()
def csrf_client(app):
    app.config["WTF_CSRF_ENABLED"] = True
    yield app.test_client()
    app.config["WTF_CSRF_ENABLED"] = False


def test_post_without_csrf_token_rejected(csrf_client):
    resp = csrf_client.post("/login", data={"email": "nobody@example.edu", "password": "nope"})
    assert resp.status_code == 400  # Flask-WTF rejects the missing token


def test_post_with_csrf_token_processed(csrf_client):
    page = csrf_client.get("/login")
    token = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', page.data).group(1).decode()
    resp = csrf_client.post("/login", data={"email": "nobody@example.edu", "password": "nope", "csrf_token": token})
    # Credentials are wrong -> 401, proving the request passed CSRF and hit
    # the real handler (the 400 above came from CSRF, not routing).
    assert resp.status_code == 401
