from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy.orm import joinedload

from app.admin.forms import ServerForm, StudentCreateForm
from app.decorators import admin_required
from app.extensions import db
from app.models import BookingRequest, Server, User
from app.services import server_service, user_service
from app.services.booking_service import BookingError, approve_request, reject_request

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.route("/dashboard")
@login_required
@admin_required
def dashboard():
    counts = {
        "users": User.query.count(),
        "servers": Server.query.count(),
        "pending": BookingRequest.query.filter_by(status="pending").count(),
        "approved": BookingRequest.query.filter_by(status="approved").count(),
        "rejected": BookingRequest.query.filter_by(status="rejected").count(),
    }
    recent_bookings = (
        BookingRequest.query.options(
            joinedload(BookingRequest.student),
            joinedload(BookingRequest.server),
        )
        .order_by(BookingRequest.created_at.desc())
        .limit(8)
        .all()
    )
    student_stats = user_service.get_student_activity_stats()
    recent_events = db.session.execute(
        db.text(
            "SELECT e.id, e.from_status, e.to_status, e.created_at, u.name, b.id AS booking_id "
            "FROM booking_status_events e "
            "LEFT JOIN users u ON u.id = e.changed_by "
            "JOIN booking_requests b ON b.id = e.booking_request_id "
            "ORDER BY e.created_at DESC LIMIT 8"
        )
    ).mappings().all()
    return render_template(
        "admin/dashboard.html",
        counts=counts,
        student_stats=student_stats,
        recent_bookings=recent_bookings,
        recent_events=recent_events,
    )


@bp.route("/users", methods=["GET", "POST"])
@login_required
@admin_required
def users():
    form = StudentCreateForm()
    created_student = None
    if request.method == "POST":
        if form.validate_on_submit():
            try:
                student, temp_pw = user_service.create_student(
                    name=form.name.data,
                    email=form.email.data,
                )
                current_app.logger.info("admin_id=%s created student_id=%s", current_user_id(), student.id)
                created_student = {
                    "id": student.id,
                    "name": student.name,
                    "email": student.email,
                    "temp_password": temp_pw,
                }
                flash(f"Student account created for {student.email}.", "success")
                form = StudentCreateForm(formdata=None)
            except user_service.UserError as exc:
                flash(str(exc), "danger")
        else:
            flash("Please correct the highlighted student fields.", "danger")

    q = request.args.get("q", "").strip()
    account_status = request.args.get("account_status", "").strip()
    activity = request.args.get("activity", "").strip()
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1

    student_stats = user_service.get_student_activity_stats()
    pagination = user_service.list_students_with_activity(
        query=q,
        account_status=account_status,
        activity=activity,
        page=page,
        per_page=10,
    )
    return render_template(
        "admin/users.html",
        form=form,
        created_student=created_student,
        student_stats=student_stats,
        pagination=pagination,
        q=q,
        account_status=account_status,
        activity=activity,
    )


@bp.route("/users/<int:user_id>")
@login_required
@admin_required
def user_detail(user_id):
    detail = user_service.get_student_detail(user_id)
    if detail is None:
        abort_404()
    return render_template("admin/user_detail.html", detail=detail)


@bp.route("/users/<int:user_id>/deactivate", methods=["POST"])
@login_required
@admin_required
def deactivate_user(user_id):
    target = db.session.get(User, user_id)
    if target is None:
        abort_404()
    try:
        user_service.set_student_active(user_id, active=False)
        current_app.logger.info("admin_id=%s deactivated student_id=%s", current_user_id(), user_id)
        flash(f"Student account {target.email} deactivated.", "info")
    except user_service.UserError as exc:
        flash(str(exc), "danger")
    if request.form.get("return_to") == "detail" and target.role == "student":
        return redirect(url_for("admin.user_detail", user_id=user_id))
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/activate", methods=["POST"])
@login_required
@admin_required
def activate_user(user_id):
    target = db.session.get(User, user_id)
    if target is None:
        abort_404()
    try:
        user_service.set_student_active(user_id, active=True)
        current_app.logger.info("admin_id=%s activated student_id=%s", current_user_id(), user_id)
        flash(f"Student account {target.email} reactivated.", "success")
    except user_service.UserError as exc:
        flash(str(exc), "danger")
    if request.form.get("return_to") == "detail" and target.role == "student":
        return redirect(url_for("admin.user_detail", user_id=user_id))
    return redirect(url_for("admin.users"))


@bp.route("/servers", methods=["GET", "POST"])
@login_required
@admin_required
def servers():
    form = ServerForm()
    if request.method == "POST" and form.validate_on_submit():
        try:
            server = server_service.create_server(
                name=form.name.data.strip(),
                cpu_cores=form.cpu_cores.data,
                ram_gb=form.ram_gb.data,
                storage_gb=form.storage_gb.data,
                operating_system=form.operating_system.data.strip(),
                description=form.description.data.strip(),
                status=form.status.data,
            )
            flash(f"Server {server.name} added.", "success")
            return redirect(url_for("admin.servers"))
        except server_service.ServerError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
    servers_list = server_service.list_servers(query=request.args.get("q", "").strip())
    return render_template("admin/servers.html", servers=servers_list, form=form)


@bp.route("/servers/<int:server_id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def edit_server(server_id):
    server = server_service.get_server(server_id)
    if server is None:
        abort_404()
    form = ServerForm(obj=server)
    if form.validate_on_submit():
        try:
            server_service.update_server(
                server_id,
                name=form.name.data.strip(),
                cpu_cores=form.cpu_cores.data,
                ram_gb=form.ram_gb.data,
                storage_gb=form.storage_gb.data,
                operating_system=form.operating_system.data.strip(),
                description=form.description.data.strip(),
                status=form.status.data,
            )
            flash("Server updated.", "success")
            return redirect(url_for("admin.servers"))
        except server_service.ServerError as exc:
            flash(str(exc), "danger")
    return render_template("admin/server_edit.html", form=form, server=server)


@bp.route("/servers/<int:server_id>/delete", methods=["POST"])
@login_required
@admin_required
def delete_server(server_id):
    try:
        server_service.delete_server(server_id)
        flash("Server deleted.", "info")
    except server_service.ServerError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.servers"))


@bp.route("/bookings")
@login_required
@admin_required
def bookings():
    status = request.args.get("status", "").strip()
    student_q = request.args.get("student", "").strip()
    server_q = request.args.get("server", "").strip()
    date_from = request.args.get("date_from", "").strip()
    date_to = request.args.get("date_to", "").strip()

    stmt = (
        BookingRequest.query.options(
            joinedload(BookingRequest.student),
            joinedload(BookingRequest.server),
            joinedload(BookingRequest.attachments),
        )
        .join(User, BookingRequest.student_id == User.id)
        .join(Server, BookingRequest.server_id == Server.id)
    )
    if status in ("pending", "approved", "rejected", "cancelled"):
        stmt = stmt.filter(BookingRequest.status == status)
    if student_q:
        like_stu = f"%{student_q}%"
        stmt = stmt.filter(db.or_(User.name.ilike(like_stu), User.email.ilike(like_stu)))
    if server_q:
        stmt = stmt.filter(Server.name.ilike(f"%{server_q}%"))
    if date_from:
        try:
            dt_from = datetime.strptime(date_from, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            stmt = stmt.filter(BookingRequest.start_time >= dt_from)
        except (ValueError, OverflowError):
            flash("Invalid 'From' date format; expected YYYY-MM-DD.", "warning")
    if date_to:
        try:
            dt_to = datetime.strptime(date_to, "%Y-%m-%d").replace(tzinfo=timezone.utc) + timedelta(days=1)
            stmt = stmt.filter(BookingRequest.start_time < dt_to)
        except (ValueError, OverflowError):
            flash("Invalid 'To' date format; expected YYYY-MM-DD.", "warning")

    items = stmt.order_by(BookingRequest.created_at.desc()).all()
    return render_template(
        "admin/bookings.html",
        bookings=items,
        status=status,
        student_q=student_q,
        server_q=server_q,
        date_from=date_from,
        date_to=date_to,
    )


@bp.route("/bookings/<int:booking_id>")
@login_required
@admin_required
def booking_detail(booking_id):
    booking = db.session.get(BookingRequest, booking_id)
    if booking is None:
        abort_404()
    return render_template("admin/booking_detail.html", booking=booking)


@bp.route("/bookings/<int:booking_id>/approve", methods=["POST"])
@login_required
@admin_required
def approve(booking_id):
    note = request.form.get("note", "").strip() or None
    try:
        approve_request(booking_id, current_admin_id(), note)
        flash(f"Booking #{booking_id} approved.", "success")
    except BookingError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.booking_detail", booking_id=booking_id))


@bp.route("/bookings/<int:booking_id>/reject", methods=["POST"])
@login_required
@admin_required
def reject(booking_id):
    note = request.form.get("note", "").strip() or None
    if not note:
        flash("A rejection reason is required.", "warning")
        return redirect(url_for("admin.booking_detail", booking_id=booking_id))
    try:
        reject_request(booking_id, current_admin_id(), note)
        flash(f"Booking #{booking_id} rejected.", "info")
    except BookingError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.booking_detail", booking_id=booking_id))


@bp.route("/bookings/<int:booking_id>/attachment/<int:attachment_id>/download")
@login_required
@admin_required
def download_attachment(booking_id, attachment_id):
    booking = db.session.get(BookingRequest, booking_id)
    attachment = next((a for a in (booking.attachments if booking else []) if a.id == attachment_id), None)
    if attachment is None:
        abort_404()

    from app.services.s3_service import StorageError, get_backend

    backend = get_backend()
    try:
        url = backend.download_url(attachment.storage_key)
        if url is not None:
            return redirect(url)
        from flask import Response

        stream = backend.retrieve_stream(attachment.storage_key)
    except StorageError as exc:
        current_app.logger.warning("admin attachment download failed for %s: %s", attachment.storage_key, exc)
        flash("The stored file is temporarily unavailable. Please retry.", "danger")
        return redirect(url_for("admin.booking_detail", booking_id=booking_id))
    return Response(
        stream,
        mimetype=attachment.content_type,
        headers={"Content-Disposition": f"attachment; filename=download_{attachment.id}"},
    )


def current_user_id():
    from flask_login import current_user

    return current_user.id


def current_admin_id():
    return current_user_id()


def abort_404():
    from flask import abort

    abort(404)
