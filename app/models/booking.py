from datetime import datetime

from sqlalchemy import CheckConstraint, column, func, text
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.user import utcnow


class BookingRequest(db.Model):
    __tablename__ = "booking_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    server_id: Mapped[int] = mapped_column(db.ForeignKey("servers.id", ondelete="CASCADE"), nullable=False, index=True)
    start_time: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), nullable=False)
    purpose: Mapped[str] = mapped_column(db.Text, nullable=False)
    status: Mapped[str] = mapped_column(db.String(20), nullable=False, default="pending")
    admin_note: Mapped[str] = mapped_column(db.Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    student = relationship("User", back_populates="bookings", foreign_keys=[student_id])
    server = relationship("Server", back_populates="bookings")
    usage_logs = relationship("UsageLog", back_populates="booking", cascade="all, delete-orphan")
    attachments = relationship("Attachment", back_populates="booking", cascade="all, delete-orphan")
    status_history = relationship("BookingStatusEvent", back_populates="booking", cascade="all, delete-orphan", order_by="BookingStatusEvent.created_at")

    __table_args__ = (
        CheckConstraint("end_time > start_time", name="ck_booking_time_order"),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')",
            name="ck_booking_status",
        ),
        # Database-level double-booking protection: two approved bookings can
        # never overlap on the same server. Half-open '[)' range => adjacent
        # bookings (end == next start) are legal. The WHERE clause limits the
        # constraint to approved rows, so pending requests may coexist until
        # approval re-checks the conflict. Requires btree_gist (migration 0001).
        ExcludeConstraint(
            (column("server_id"), "="),
            (func.tstzrange(column("start_time"), column("end_time"), text("'[)'")), "&&"),
            name="ex_booking_no_approved_overlap",
            using="gist",
            where=text("status = 'approved'"),
        ),
    )

    def overlaps(self, other_start: datetime, other_end: datetime) -> bool:
        """Application-level half-open interval overlap check [start, end)."""
        return self.start_time < other_end and other_start < self.end_time

    def __repr__(self):
        return f"<BookingRequest {self.id} server={self.server_id} {self.status}>"
