from datetime import datetime

from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.user import utcnow


class Attachment(db.Model):
    """Metadata row for a file whose bytes live in the configured storage
    backend (S3 in production, documented local adapter in development)."""

    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_request_id: Mapped[int] = mapped_column(
        db.ForeignKey("booking_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    uploaded_by: Mapped[int] = mapped_column(
        db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    original_filename: Mapped[str] = mapped_column(db.String(255), nullable=False)
    # Application-generated safe key; never derived from the uploaded name.
    storage_key: Mapped[str] = mapped_column(db.String(512), unique=True, nullable=False)
    content_type: Mapped[str] = mapped_column(db.String(120), nullable=False)
    file_size: Mapped[int] = mapped_column(db.BigInteger, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), default=utcnow)

    booking = relationship("BookingRequest", back_populates="attachments")
    uploader = relationship("User", back_populates="uploaded_attachments", foreign_keys=[uploaded_by])
