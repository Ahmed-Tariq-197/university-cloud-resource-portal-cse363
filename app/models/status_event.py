from datetime import datetime

from sqlalchemy import CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.user import utcnow


class BookingStatusEvent(db.Model):
    """Append-only history of booking status transitions."""

    __tablename__ = "booking_status_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_request_id: Mapped[int] = mapped_column(
        db.ForeignKey("booking_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_status: Mapped[str] = mapped_column(db.String(20), nullable=False)
    to_status: Mapped[str] = mapped_column(db.String(20), nullable=False)
    changed_by: Mapped[int] = mapped_column(db.ForeignKey("users.id"), nullable=True)
    note: Mapped[str] = mapped_column(db.Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        CheckConstraint(
            "to_status IN ('pending', 'approved', 'rejected', 'cancelled')",
            name="ck_status_event_to",
        ),
    )

    booking = relationship("BookingRequest", back_populates="status_history")
