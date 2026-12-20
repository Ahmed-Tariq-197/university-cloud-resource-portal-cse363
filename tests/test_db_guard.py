"""Tests for the destructive-fixture safety guard (audit item J).

These are pure URL checks; no database connection is made either way.
"""
import pytest

from tests.conftest import assert_test_database


def test_accepts_disposable_test_database():
    assert_test_database("postgresql+psycopg2://portal:pw@127.0.0.1:5432/cloud_portal_test")


def test_rejects_plain_database_name():
    with pytest.raises(RuntimeError):
        assert_test_database("postgresql+psycopg2://portal:pw@127.0.0.1:5432/cloud_portal")


def test_rejects_production_like_host():
    with pytest.raises(RuntimeError):
        assert_test_database(
            "postgresql+psycopg2://portal:pw@mydb.abc123.rds.amazonaws.com:5432/cloud_portal_test"
        )


def test_rejects_empty_database_name():
    with pytest.raises(RuntimeError):
        assert_test_database("postgresql+psycopg2://portal:pw@127.0.0.1:5432/")


def test_message_never_contains_credentials():
    with pytest.raises(RuntimeError) as exc:
        assert_test_database("postgresql+psycopg2://portal:sup3rs3cr3t@127.0.0.1:5432/cloud_portal")
    assert "sup3rs3cr3t" not in str(exc.value)
