from datetime import datetime

from sqlalchemy import CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.user import utcnow


class Server(db.Model):
    """A SIMULATED computing resource record. These are database rows only;
    they do not represent real university servers or EC2 instances."""

    __tablename__ = "servers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(db.String(120), unique=True, nullable=False)
    cpu_cores: Mapped[int] = mapped_column(db.Integer, nullable=False)
    ram_gb: Mapped[int] = mapped_column(db.Integer, nullable=False)
    storage_gb: Mapped[int] = mapped_column(db.Integer, nullable=False)
    operating_system: Mapped[str] = mapped_column(db.String(80), nullable=False)
    description: Mapped[str] = mapped_column(db.Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(db.String(20), nullable=False, default="available")
    created_at: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    __table_args__ = (
        CheckConstraint("status IN ('available', 'busy', 'maintenance')", name="ck_server_status"),
        CheckConstraint("cpu_cores > 0", name="ck_server_cpu"),
        CheckConstraint("ram_gb > 0", name="ck_server_ram"),
        CheckConstraint("storage_gb > 0", name="ck_server_storage"),
    )

    bookings = relationship("BookingRequest", back_populates="server")

    def __repr__(self):
        return f"<Server {self.name} ({self.status})>"
