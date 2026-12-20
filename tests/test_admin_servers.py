"""Admin server-management regression tests (duplicate unique names)."""
from tests.conftest import ADMIN_PASSWORD, login


def _server_id(app, name):
    from app.extensions import db
    from app.models import Server

    with app.app_context():
        return db.session.query(Server).filter_by(name=name).one().id


def _edit(client, sid, name, cpu=4, ram=16, storage=100, os_="Ubuntu 22.04",
          desc="edited", status="available"):
    return client.post(
        f"/admin/servers/{sid}/edit",
        data={
            "name": name, "cpu_cores": str(cpu), "ram_gb": str(ram),
            "storage_gb": str(storage), "operating_system": os_,
            "description": desc, "status": status,
        },
        follow_redirects=True,
    )


def test_rename_to_duplicate_name_shows_error_not_500(client, users, app):
    """Regression: a duplicate unique name must flash a friendly message,
    roll back, and leave the original record untouched (previously 500)."""
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    s1 = _server_id(app, "test-srv-1")
    resp = _edit(client, s1, name="test-srv-2")
    assert resp.status_code == 200
    assert b"already exists" in resp.data

    from app.extensions import db
    from app.models import Server

    with app.app_context():
        srv = db.session.get(Server, s1)
        assert srv.name == "test-srv-1"  # unchanged
        assert db.session.query(Server).count() == 4


def test_rename_to_new_unique_name_succeeds(client, users, app):
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    s1 = _server_id(app, "test-srv-1")
    resp = _edit(client, s1, name="renamed-node")
    assert b"Server updated" in resp.data

    from app.extensions import db
    from app.models import Server

    with app.app_context():
        assert db.session.get(Server, s1).name == "renamed-node"


def test_create_duplicate_name_shows_error(client, users, app):
    login(client, "admin@example.edu", ADMIN_PASSWORD)
    resp = client.post(
        "/admin/servers",
        data={
            "name": "test-srv-1", "cpu_cores": "2", "ram_gb": "8",
            "storage_gb": "50", "operating_system": "Debian 12",
            "description": "dupe", "status": "available",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"already exists" in resp.data

    from app.extensions import db
    from app.models import Server

    with app.app_context():
        assert db.session.query(Server).count() == 4
