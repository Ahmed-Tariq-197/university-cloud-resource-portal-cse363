"""Flask CLI commands: safe admin creation and synthetic seed data.

No production credentials are hardcoded; seed passwords come from
environment variables with clearly-labelled development defaults.
"""
import os

import click
from flask.cli import with_appcontext

from app.extensions import db
from app.models import BookingRequest, Server, User

SEED_SERVERS = [
    dict(name="lab-cpu-01", cpu_cores=8, ram_gb=32, storage_gb=500,
         operating_system="Ubuntu 22.04 LTS",
         description="General-purpose compute node for programming assignments.",
         status="available"),
    dict(name="lab-cpu-02", cpu_cores=8, ram_gb=32, storage_gb=500,
         operating_system="Ubuntu 22.04 LTS",
         description="General-purpose compute node, identical to lab-cpu-01.",
         status="available"),
    dict(name="lab-gpu-01", cpu_cores=16, ram_gb=64, storage_gb=1000,
         operating_system="Ubuntu 22.04 LTS (CUDA drivers installed)",
         description="GPU workstation for ML coursework and small research runs.",
         status="available"),
    dict(name="lab-mem-01", cpu_cores=8, ram_gb=128, storage_gb=1000,
         operating_system="Debian 12",
         description="High-memory node for simulations and large datasets.",
         status="available"),
    dict(name="lab-legacy-01", cpu_cores=4, ram_gb=16, storage_gb=250,
         operating_system="CentOS 7",
         description="Legacy node kept for compatibility testing.",
         status="maintenance"),
    dict(name="lab-arm-01", cpu_cores=16, ram_gb=32, storage_gb=500,
         operating_system="Amazon Linux 2023 (ARM)",
         description="ARM node for cross-compilation and ARM experiments.",
         status="available"),
]

SEED_STUDENTS = [
    dict(name="Alice Student", email="alice@student.example"),
    dict(name="Bob Student", email="bob@student.example"),
    dict(name="Carla Student", email="carla@student.example"),
]


@click.group(name="portal")
def portal():
    """Portal administration commands."""


@portal.command("create-admin")
@click.option("--email", prompt=True)
@click.option("--name", prompt=True, default="Portal Admin")
@click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
@with_appcontext
def create_admin(email, name, password):
    """Create an administrator account interactively (no hardcoded creds)."""
    if User.query.filter_by(email=email).first():
        raise click.ClickException(f"A user with {email} already exists.")
    user = User(name=name, email=email, role="admin")
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    click.echo(f"Admin {email} created.")


@portal.command("seed")
@with_appcontext
def seed():
    """Insert synthetic servers and test accounts (idempotent)."""
    admin_email = os.environ.get("SEED_ADMIN_EMAIL", "admin@example.edu")
    admin_password = os.environ.get("SEED_ADMIN_PASSWORD", "")
    student_password = os.environ.get("SEED_STUDENT_PASSWORD", "")

    if not admin_password or not student_password:
        raise click.ClickException(
            "Set SEED_ADMIN_PASSWORD and SEED_STUDENT_PASSWORD before seeding. "
            "Seed data uses synthetic accounts only."
        )

    created = []
    if not User.query.filter_by(email=admin_email).first():
        admin = User(name="Portal Admin", email=admin_email, role="admin")
        admin.set_password(admin_password)
        db.session.add(admin)
        created.append(f"admin {admin_email}")

    for s in SEED_STUDENTS:
        if not User.query.filter_by(email=s["email"]).first():
            user = User(name=s["name"], email=s["email"], role="student")
            user.set_password(student_password)
            db.session.add(user)
            created.append(f"student {s['email']}")

    for srv in SEED_SERVERS:
        if not Server.query.filter_by(name=srv["name"]).first():
            db.session.add(Server(**srv))
            created.append(f"server {srv['name']}")

    db.session.commit()
    click.echo(f"Seeded: {', '.join(created) if created else 'nothing new (already present)'}")


def register(app):
    app.cli.add_command(portal)
