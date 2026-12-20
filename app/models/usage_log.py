from datetime import datetime

from sqlalchemy import CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.user import utcnow


class UsageLog(db.Model):
    """Usage derived from booking records. This is NOT live monitoring of real
    servers; it reflects the booked window of approved requests."""

    __tablename__ = "usage_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_request_id: Mapped[int] = mapped_column(
        db.ForeignKey("booking_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actual_start: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), nullable=True)
    actual_end: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(db.String(20), nullable=False, default="scheduled")
    created_at: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled', 'in_progress', 'completed')",
            name="ck_usage_status",
        ),
    )

    booking = relationship("BookingRequest", back_populates="usage_logs")
