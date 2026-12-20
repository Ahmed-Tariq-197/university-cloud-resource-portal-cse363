"""Student account management and booking activity reporting services."""
import math
import secrets
import string
from dataclasses import dataclass

from sqlalchemy import and_, case, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import BookingRequest, BookingStatusEvent, Server, User


class UserError(Exception):
    """User-facing validation or account management failure."""


@dataclass
class StudentActivityRow:
    user: User
    total_bookings: int
    pending_bookings: int
    approved_bookings: int
    rejected_bookings: int
    cancelled_bookings: int
    categories: list[str]

    @property
    def never_booked(self) -> bool:
        return self.total_bookings == 0


@dataclass
class StudentPage:
    items: list[StudentActivityRow]
    page: int
    per_page: int
    total: int
    pages: int
    has_prev: bool
    has_next: bool
    prev_num: int
    next_num: int


def generate_temporary_password(length: int = 16) -> str:
    """Generate a cryptographically secure random temporary password.

    Guarantees at least 2 uppercase, 2 lowercase, 2 digits, and 2 symbols,
    shuffled via SystemRandom. Never persisted or logged in plaintext.
    """
    if length < 12:
        length = 12
    upper = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    lower = "abcdefghijkmnopqrstuvwxyz"
    digits = "23456789"
    symbols = "!@#$%*-_"
    alphabet = upper + lower + digits + symbols
    chars = (
        [secrets.choice(upper) for _ in range(2)]
        + [secrets.choice(lower) for _ in range(2)]
        + [secrets.choice(digits) for _ in range(2)]
        + [secrets.choice(symbols) for _ in range(2)]
        + [secrets.choice(alphabet) for _ in range(length - 8)]
    )
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def classify_activity(total: int, pending: int, approved: int, rejected: int) -> list[str]:
    """Return non-mutually-exclusive activity category keys for a student."""
    if total == 0:
        return ["never_booked"]
    cats: list[str] = []
    if pending > 0:
        cats.append("has_pending")
    if approved > 0:
        cats.append("has_approved")
    if rejected > 0:
        cats.append("has_rejected")
    if approved == 0:
        cats.append("no_approval")
    return cats


def create_student(name: str, email: str) -> tuple[User, str]:
    """Create a student-only account with a one-time temporary password."""
    clean_name = (name or "").strip()
    clean_email = (email or "").strip().lower()
    if not clean_name:
        raise UserError("Student full name is required.")
    if not clean_email:
        raise UserError("Student email address is required.")

    if User.query.filter_by(email=clean_email).first() is not None:
        raise UserError("An account with that email address already exists.")

    temp_password = generate_temporary_password()
    student = User(
        name=clean_name,
        email=clean_email,
        role="student",
        is_active=True,
        must_change_password=True,
    )
    student.set_password(temp_password)
    db.session.add(student)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise UserError("An account with that email address already exists.")
    return student, temp_password


def set_student_active(user_id: int, active: bool) -> User:
    """Activate or deactivate a student account without deleting booking data."""
    user = db.session.get(User, user_id)
    if user is None:
        raise UserError("Student account not found.")
    if user.role != "student":
        raise UserError("Administrator accounts cannot be modified through student management.")
    user.is_active = bool(active)
    db.session.commit()
    return user


def _student_aggregate_columns():
    total_col = func.count(BookingRequest.id).label("total_bookings")
    pending_col = func.coalesce(
        func.sum(case((BookingRequest.status == "pending", 1), else_=0)), 0
    ).label("pending_bookings")
    approved_col = func.coalesce(
        func.sum(case((BookingRequest.status == "approved", 1), else_=0)), 0
    ).label("approved_bookings")
    rejected_col = func.coalesce(
        func.sum(case((BookingRequest.status == "rejected", 1), else_=0)), 0
    ).label("rejected_bookings")
    cancelled_col = func.coalesce(
        func.sum(case((BookingRequest.status == "cancelled", 1), else_=0)), 0
    ).label("cancelled_bookings")
    return total_col, pending_col, approved_col, rejected_col, cancelled_col


def get_student_activity_stats() -> dict[str, int]:
    """Compute all 8 student-only dashboard statistics in a single SQL query."""
    total_col, pending_col, approved_col, rejected_col, _ = _student_aggregate_columns()
    per_student = (
        db.session.query(
            User.id.label("uid"),
            User.is_active.label("is_active"),
            total_col,
            pending_col,
            approved_col,
            rejected_col,
        )
        .outerjoin(BookingRequest, BookingRequest.student_id == User.id)
        .filter(User.role == "student")
        .group_by(User.id, User.is_active)
        .subquery()
    )

    row = db.session.query(
        func.count(per_student.c.uid),
        func.coalesce(func.sum(case((per_student.c.is_active.is_(True), 1), else_=0)), 0),
        func.coalesce(func.sum(case((per_student.c.is_active.is_(False), 1), else_=0)), 0),
        func.coalesce(func.sum(case((per_student.c.total_bookings > 0, 1), else_=0)), 0),
        func.coalesce(func.sum(case((per_student.c.total_bookings == 0, 1), else_=0)), 0),
        func.coalesce(func.sum(case((per_student.c.pending_bookings > 0, 1), else_=0)), 0),
        func.coalesce(func.sum(case((per_student.c.approved_bookings > 0, 1), else_=0)), 0),
        func.coalesce(func.sum(case((per_student.c.rejected_bookings > 0, 1), else_=0)), 0),
    ).one()

    return {
        "total_students": int(row[0] or 0),
        "active_students": int(row[1] or 0),
        "inactive_students": int(row[2] or 0),
        "students_who_booked": int(row[3] or 0),
        "students_never_booked": int(row[4] or 0),
        "students_with_pending": int(row[5] or 0),
        "students_with_approved": int(row[6] or 0),
        "students_with_rejected": int(row[7] or 0),
    }


def list_students_with_activity(
    query: str = "",
    account_status: str = "",
    activity: str = "",
    page: int = 1,
    per_page: int = 10,
) -> StudentPage:
    """List students with aggregated booking metrics, filters, and pagination."""
    total_col, pending_col, approved_col, rejected_col, cancelled_col = _student_aggregate_columns()

    stmt = (
        db.session.query(
            User,
            total_col,
            pending_col,
            approved_col,
            rejected_col,
            cancelled_col,
        )
        .outerjoin(BookingRequest, BookingRequest.student_id == User.id)
        .filter(User.role == "student")
    )

    clean_q = (query or "").strip()
    if clean_q:
        like = f"%{clean_q}%"
        stmt = stmt.filter(db.or_(User.name.ilike(like), User.email.ilike(like)))

    if account_status == "active":
        stmt = stmt.filter(User.is_active.is_(True))
    elif account_status == "inactive":
        stmt = stmt.filter(User.is_active.is_(False))

    stmt = stmt.group_by(User.id)

    having_filters = {
        "never_booked": total_col == 0,
        "booked": total_col > 0,
        "has_pending": pending_col > 0,
        "has_approved": approved_col > 0,
        "has_rejected": rejected_col > 0,
        "no_approval": and_(total_col > 0, approved_col == 0),
    }
    if activity in having_filters:
        stmt = stmt.having(having_filters[activity])

    total_matching = stmt.count()
    pages = max(1, math.ceil(total_matching / per_page)) if total_matching else 1
    page = max(1, min(page, pages))

    rows = (
        stmt.order_by(User.created_at.desc(), User.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    items = []
    for user, tot, pend, appr, rej, canc in rows:
        tot_i, pend_i, appr_i, rej_i, canc_i = int(tot), int(pend), int(appr), int(rej), int(canc)
        items.append(
            StudentActivityRow(
                user=user,
                total_bookings=tot_i,
                pending_bookings=pend_i,
                approved_bookings=appr_i,
                rejected_bookings=rej_i,
                cancelled_bookings=canc_i,
                categories=classify_activity(tot_i, pend_i, appr_i, rej_i),
            )
        )

    return StudentPage(
        items=items,
        page=page,
        per_page=per_page,
        total=total_matching,
        pages=pages,
        has_prev=page > 1,
        has_next=page < pages,
        prev_num=page - 1,
        next_num=page + 1,
    )


def get_student_detail(user_id: int) -> dict | None:
    """Return student profile, booking summary, bookings, and status events."""
    student = User.query.filter_by(id=user_id, role="student").first()
    if student is None:
        return None

    bookings = (
        BookingRequest.query.options(
            joinedload(BookingRequest.server),
            joinedload(BookingRequest.attachments),
        )
        .filter_by(student_id=student.id)
        .order_by(BookingRequest.created_at.desc())
        .all()
    )

    total = len(bookings)
    pending = sum(1 for b in bookings if b.status == "pending")
    approved = sum(1 for b in bookings if b.status == "approved")
    rejected = sum(1 for b in bookings if b.status == "rejected")
    cancelled = sum(1 for b in bookings if b.status == "cancelled")

    events = (
        db.session.query(BookingStatusEvent, BookingRequest, Server)
        .join(BookingRequest, BookingRequest.id == BookingStatusEvent.booking_request_id)
        .join(Server, Server.id == BookingRequest.server_id)
        .filter(BookingRequest.student_id == student.id)
        .order_by(BookingStatusEvent.created_at.desc())
        .limit(15)
        .all()
    )

    return {
        "student": student,
        "summary": {
            "total": total,
            "pending": pending,
            "approved": approved,
            "rejected": rejected,
            "cancelled": cancelled,
        },
        "categories": classify_activity(total, pending, approved, rejected),
        "bookings": bookings,
        "events": events,
    }
