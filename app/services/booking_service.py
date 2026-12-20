"""Booking business logic: creation, cancellation, approval, rejection.

Overlap protection runs at TWO levels:
1. Application check (friendly errors, pre-validation).
2. PostgreSQL exclusion constraint (authoritative, race-proof backstop).

Approvals take a row lock on the server so two concurrent admin approvals
for the same server and overlapping window cannot both pass the pre-check;
even if they did, the exclusion constraint rejects the second commit.
"""
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import BookingRequest, BookingStatusEvent, Server, UsageLog


class BookingError(Exception):
    """User-facing validation failure with a safe message."""


@dataclass
class Conflict:
    booking_id: int
    server_name: str
    start_time: datetime
    end_time: datetime


def _aware(dt: datetime) -> datetime:
    # Forms provide naive local times; treat them as UTC so that range
    # comparisons against timestamptz are unambiguous.
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _utcnow() -> datetime:
    """Current UTC time. Kept as a small helper so tests can pin the boundary."""
    return datetime.now(timezone.utc)


def find_overlap(server_id: int, start: datetime, end: datetime, exclude_id: int | None = None) -> BookingRequest | None:
    """Return an APPROVED booking on the server overlapping [start, end)."""
    stmt = (
        select(BookingRequest)
        .where(
            BookingRequest.server_id == server_id,
            BookingRequest.status == "approved",
            BookingRequest.start_time < end,
            start < BookingRequest.end_time,
        )
        .limit(1)
    )
    if exclude_id is not None:
        stmt = stmt.where(BookingRequest.id != exclude_id)
    return db.session.execute(stmt).scalars().first()


def create_request(student_id: int, server_id: int, start: datetime, end: datetime,
                   purpose: str) -> BookingRequest:
    start, end = _aware(start), _aware(end)
    # A new student request must start in the future. The comparison is
    # timezone-aware UTC; a start equal to the current UTC instant is accepted.
    if start < _utcnow():
        raise BookingError("The start time must be in the future (UTC).")
    if end <= start:
        raise BookingError("The end time must be later than the start time.")
    if not purpose or not purpose.strip():
        raise BookingError("A booking purpose is required.")

    server = db.session.get(Server, server_id)
    if server is None:
        raise BookingError("Unknown server.")
    if server.status == "maintenance":
        # Students cannot even submit a request for a maintenance server;
        # the approval path keeps its own check as defence in depth.
        raise BookingError(f"{server.name} is under maintenance and cannot be booked.")

    booking = BookingRequest(
        student_id=student_id,
        server_id=server_id,
        start_time=start,
        end_time=end,
        purpose=purpose.strip(),
        status="pending",
    )
    db.session.add(booking)
    db.session.flush()
    db.session.add(BookingStatusEvent(
        booking_request_id=booking.id, from_status="new", to_status="pending",
        changed_by=student_id, note="Booking request submitted.",
    ))
    db.session.commit()
    return booking


def cancel_request(booking_id: int, student_id: int) -> BookingRequest:
    """Student-initiated cancellation, allowed while pending or approved.

    UsageLog lifecycle in the MVP: a 'scheduled' row is created on approval
    and REMOVED when an approved booking is cancelled, so simulated usage
    always mirrors currently-approved bookings. The 'in_progress' /
    'completed' transitions are intentionally NOT implemented: the portal
    never touches real servers, so there is no telemetry to mark a window
    started or finished (documented in docs/DATABASE_DESIGN.md).
    """
    booking = db.session.get(BookingRequest, booking_id)
    if booking is None or booking.student_id != student_id:
        # Do not disclose existence of other students' records.
        raise BookingError("Booking not found.")
    if booking.status not in ("pending", "approved"):
        raise BookingError(f"A {booking.status} booking cannot be cancelled.")
    old = booking.status
    booking.status = "cancelled"
    if old == "approved":
        db.session.query(UsageLog).filter(
            UsageLog.booking_request_id == booking.id,
            UsageLog.status == "scheduled",
        ).delete(synchronize_session=False)
    db.session.add(BookingStatusEvent(
        booking_request_id=booking.id, from_status=old, to_status="cancelled",
        changed_by=student_id, note="Cancelled by student.",
    ))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise BookingError("The booking changed while you were editing it; please retry.")
    return booking


def approve_request(booking_id: int, admin_id: int, note: str | None = None) -> BookingRequest:
    booking = db.session.get(BookingRequest, booking_id)
    if booking is None:
        raise BookingError("Booking not found.")
    if booking.status != "pending":
        raise BookingError(f"Only pending bookings can be approved (this one is {booking.status}).")

    # Serialize concurrent approvals per server. FOR UPDATE requires a plain
    # (non-ORM) statement here; the lock is held until the commit below.
    db.session.execute(
        text("SELECT id FROM servers WHERE id = :sid FOR UPDATE"),
        {"sid": booking.server_id},
    )
    server = db.session.get(Server, booking.server_id)
    if server.status == "maintenance":
        db.session.rollback()
        raise BookingError(f"{server.name} is in maintenance and cannot receive approved bookings.")

    # Re-check conflicts AT APPROVAL TIME (pending requests may have
    # overlapped with bookings approved after this one was created).
    conflict = find_overlap(booking.server_id, booking.start_time, booking.end_time, exclude_id=booking.id)
    if conflict is not None:
        db.session.rollback()
        raise BookingError(
            f"Conflict: booking #{conflict.id} already holds {server.name} "
            f"from {conflict.start_time:%Y-%m-%d %H:%M} to {conflict.end_time:%Y-%m-%d %H:%M} UTC."
        )

    booking.status = "approved"
    booking.admin_note = note
    db.session.add(BookingStatusEvent(
        booking_request_id=booking.id, from_status="pending", to_status="approved",
        changed_by=admin_id, note=note,
    ))
    db.session.add(UsageLog(
        booking_request_id=booking.id,
        actual_start=booking.start_time,
        actual_end=booking.end_time,
        status="scheduled",
    ))
    try:
        db.session.commit()
    except IntegrityError:
        # Lost a race against another approval: the exclusion constraint fired.
        db.session.rollback()
        raise BookingError("Another approval claimed this window first (conflict detected by the database).")
    return booking


def reject_request(booking_id: int, admin_id: int, note: str | None = None) -> BookingRequest:
    booking = db.session.get(BookingRequest, booking_id)
    if booking is None:
        raise BookingError("Booking not found.")
    if booking.status != "pending":
        raise BookingError(f"Only pending bookings can be rejected (this one is {booking.status}).")
    booking.status = "rejected"
    booking.admin_note = note
    db.session.add(BookingStatusEvent(
        booking_request_id=booking.id, from_status="pending", to_status="rejected",
        changed_by=admin_id, note=note,
    ))
    db.session.commit()
    return booking


def list_student_bookings(student_id: int, limit: int = 10) -> list[BookingRequest]:
    """Return only one student's bookings, newest start time first."""
    safe_limit = max(1, min(int(limit), 20))
    return (
        BookingRequest.query.filter_by(student_id=student_id)
        .order_by(BookingRequest.start_time.desc())
        .limit(safe_limit)
        .all()
    )
