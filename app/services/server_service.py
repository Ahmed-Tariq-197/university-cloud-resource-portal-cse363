"""Server inventory management (simulated records only)."""
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import BookingRequest, Server


class ServerError(Exception):
    pass


def _duplicate_name_message() -> str:
    return "A server with that name already exists. The name must be unique."


def list_servers(query: str = "", status: str = "", os_filter: str = ""):
    stmt = Server.query
    if query:
        like = f"%{query}%"
        stmt = stmt.filter(
            db.or_(
                Server.name.ilike(like),
                Server.operating_system.ilike(like),
                Server.description.ilike(like),
            )
        )
    if status:
        stmt = stmt.filter(Server.status == status)
    if os_filter:
        stmt = stmt.filter(Server.operating_system.ilike(f"%{os_filter}%"))
    return stmt.order_by(Server.name).all()


def get_server(server_id: int) -> Server | None:
    return db.session.get(Server, server_id)


def create_server(**fields) -> Server:
    server = Server(**fields)
    db.session.add(server)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise ServerError(_duplicate_name_message())
    return server


def update_server(server_id: int, **fields) -> Server:
    server = db.session.get(Server, server_id)
    if server is None:
        raise ServerError("Server not found.")
    for key, value in fields.items():
        if value is not None and hasattr(server, key):
            setattr(server, key, value)
    try:
        db.session.commit()
    except IntegrityError:
        # Unique name clash: roll back so the existing record keeps its data.
        db.session.rollback()
        raise ServerError(_duplicate_name_message())
    return server


def delete_server(server_id: int) -> None:
    """Delete only when safe: refuse if any pending/approved booking exists."""
    server = db.session.get(Server, server_id)
    if server is None:
        raise ServerError("Server not found.")
    active = BookingRequest.query.filter(
        BookingRequest.server_id == server_id,
        BookingRequest.status.in_(("pending", "approved")),
    ).count()
    if active:
        raise ServerError(
            f"Cannot delete {server.name}: {active} pending/approved booking(s) still reference it. "
            "Set it to 'maintenance' or resolve the bookings first."
        )
    db.session.delete(server)
    db.session.commit()
