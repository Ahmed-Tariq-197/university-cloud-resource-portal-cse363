from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
import asyncio
import os
from flask_login import current_user, login_required

from app.decorators import student_required
from app.extensions import db
from app.models import BookingRequest, Server
from app.services import server_service
from app.services.booking_service import BookingError, cancel_request, create_request
from app.student.forms import BookingForm

bp = Blueprint("student", __name__, url_prefix="/student")


def _own_booking_or_404(booking_id: int) -> BookingRequest:
    """Server-side ownership check: a student can only ever see their own
    booking. Admins are handled in the admin blueprint, not here."""
    booking = db.session.get(BookingRequest, booking_id)
    if booking is None or booking.student_id != current_user.id:
        # Same 404 for "does not exist" and "not yours": no enumeration.
        abort_404()
    return booking


def abort_404():
    from flask import abort

    abort(404)


@bp.route("/dashboard")
@login_required
@student_required
def dashboard():
    counts = {
        "available": Server.query.filter_by(status="available").count(),
        "pending": BookingRequest.query.filter_by(student_id=current_user.id, status="pending").count(),
        "approved": BookingRequest.query.filter_by(student_id=current_user.id, status="approved").count(),
        "rejected": BookingRequest.query.filter_by(student_id=current_user.id, status="rejected").count(),
    }
    recent = (
        BookingRequest.query.filter_by(student_id=current_user.id)
        .order_by(BookingRequest.created_at.desc())
        .limit(5)
        .all()
    )
    return render_template("student/dashboard.html", counts=counts, recent=recent)


@bp.route("/servers")
@login_required
@student_required
def servers():
    servers_list = server_service.list_servers(
        query=request.args.get("q", "").strip(),
        status=request.args.get("status", "").strip(),
    )
    return render_template(
        "student/servers.html",
        servers=servers_list,
        q=request.args.get("q", ""),
        status=request.args.get("status", ""),
    )


@bp.route("/servers/<int:server_id>")
@login_required
@student_required
def server_detail(server_id):
    server = server_service.get_server(server_id)
    if server is None:
        abort_404()
    return render_template("student/server_detail.html", server=server)


@bp.route("/bookings/new/<int:server_id>", methods=["GET", "POST"])
@login_required
@student_required
def new_booking(server_id):
    server = server_service.get_server(server_id)
    if server is None:
        abort_404()
    if server.status == "maintenance":
        # Server-side gate, not just the dropdown: maintenance servers are
        # not bookable at all.
        flash(f"{server.name} is under maintenance and cannot be booked.", "warning")
        return redirect(url_for("student.server_detail", server_id=server.id))

    form = BookingForm()
    form.server_id.choices = [
        (s.id, f"{s.name} — {s.operating_system}")
        for s in Server.query.filter(Server.status != "maintenance").order_by(Server.name)
    ]
    if request.method == "GET":
        # Prefill ONLY on GET: a POST must keep the server the student
        # actually selected in the form.
        form.server_id.data = server_id

    if form.validate_on_submit():
        # Transaction order: store the upload FIRST, then create the booking.
        # A storage failure therefore never leaves an attachmentless booking
        # behind, and a failed booking creation cleans up the stored object.
        attachment_file = request.files.get("attachment")
        stored = None
        if attachment_file and attachment_file.filename:
            from app.services.s3_service import StorageError, UnsafeUpload, discard_upload, save_upload

            try:
                stored = save_upload(attachment_file)
            except UnsafeUpload as exc:
                flash(f"Attachment was not accepted: {exc}", "warning")
                return render_template("student/booking_form.html", form=form, server=server)
            except StorageError as exc:
                flash(str(exc), "danger")
                return render_template("student/booking_form.html", form=form, server=server)

        try:
            booking = create_request(
                student_id=current_user.id,
                server_id=int(form.server_id.data),
                start=form.start_time.data,
                end=form.end_time.data,
                purpose=form.purpose.data,
            )
        except BookingError as exc:
            if stored is not None:
                discard_upload(stored)
            flash(str(exc), "danger")
            return render_template("student/booking_form.html", form=form, server=server)

        if stored is not None:
            from app.models import Attachment
            from app.services.s3_service import discard_upload

            try:
                db.session.add(Attachment(
                    booking_request_id=booking.id,
                    uploaded_by=current_user.id,
                    original_filename=attachment_file.filename[:255],
                    storage_key=stored.storage_key,
                    content_type=stored.content_type,
                    file_size=stored.file_size,
                ))
                db.session.commit()
            except Exception:
                db.session.rollback()
                discard_upload(stored)
                flash("The booking could not be recorded with its attachment. Please retry.", "danger")
                return render_template("student/booking_form.html", form=form, server=server)
            flash("Booking request and attachment submitted.", "success")
        else:
            flash("Booking request submitted.", "success")
        return redirect(url_for("student.booking_detail", booking_id=booking.id))
    elif form.errors:
        flash("Please correct the highlighted fields.", "danger")
    return render_template("student/booking_form.html", form=form, server=server)


@bp.route("/bookings")
@login_required
@student_required
def bookings():
    items = (
        BookingRequest.query.filter_by(student_id=current_user.id)
        .order_by(BookingRequest.start_time.desc())
        .all()
    )
    return render_template("student/bookings.html", bookings=items)


@bp.route("/bookings/<int:booking_id>")
@login_required
@student_required
def booking_detail(booking_id):
    booking = _own_booking_or_404(booking_id)
    return render_template("student/booking_detail.html", booking=booking)


@bp.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
@login_required
@student_required
def cancel_booking(booking_id):
    booking = _own_booking_or_404(booking_id)
    try:
        cancel_request(booking.id, current_user.id)
        flash("Booking cancelled.", "info")
    except BookingError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("student.booking_detail", booking_id=booking.id))


@bp.route("/bookings/<int:booking_id>/attachment/<int:attachment_id>/download")
@login_required
@student_required
def download_attachment(booking_id, attachment_id):
    """Controlled download path. Ownership checked server-side BEFORE any
    file bytes are read. For S3 we redirect to a short-lived presigned URL;
    for the local dev adapter we proxy the stream."""
    booking = _own_booking_or_404(booking_id)
    attachment = next((a for a in booking.attachments if a.id == attachment_id), None)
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
        # Never expose internal exception details; log server-side only.
        current_app.logger.warning("attachment download failed for %s: %s", attachment.storage_key, exc)
        flash("The stored file is temporarily unavailable. Please retry or contact the lab staff.", "danger")
        return redirect(url_for("student.booking_detail", booking_id=booking.id))
    return Response(
        stream,
        mimetype=attachment.content_type,
        headers={"Content-Disposition": f"attachment; filename=download_{attachment.id}"},
    )


async def _run_portal_assistant(user_id: int, role: str, prompt: str) -> dict:
    """Run the built-in agent against the same authenticated remote MCP endpoint."""
    from openai import AsyncOpenAI
    import httpx2
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client

    from bonus.agent_loop import run_dynamic_tool_loop
    from bonus.auth_tokens import create_agent_token

    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("The built-in AI assistant is not configured yet (OPENAI_API_KEY is missing).")
    token = create_agent_token(user_id, role)
    mcp_url = os.environ.get("MCP_INTERNAL_URL", "http://mcp:8001/mcp")
    model = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
    base_url = os.environ.get("OPENAI_BASE_URL", "").strip() or None
    llm_client = AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=90.0)

    try:
        async with httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx2.Timeout(30.0, read=120.0),
        ) as http_client:
            transport = streamable_http_client(mcp_url, http_client=http_client)
            async with Client(transport) as mcp_client:
                return await run_dynamic_tool_loop(
                    mcp_client=mcp_client,
                    llm_client=llm_client,
                    model=model,
                    prompt=prompt,
                    max_rounds=6,
                    max_tool_calls=8,
                )
    finally:
        await llm_client.close()


@bp.route("/assistant", methods=["GET", "POST"])
@login_required
@student_required
def assistant():
    answer = None
    tool_trace = []
    prompt = ""
    error = None
    if request.method == "POST":
        prompt = request.form.get("prompt", "").strip()
        if not prompt:
            error = "Enter a task for the assistant."
        elif len(prompt) > 3000:
            error = "The request must be 3,000 characters or fewer."
        else:
            try:
                result = asyncio.run(_run_portal_assistant(current_user.id, current_user.role, prompt))
                answer = result.get("answer")
                tool_trace = result.get("tool_trace", [])
            except Exception as exc:
                # Keep credentials, provider responses, and internal endpoint details out of the UI/logs.
                current_app.logger.warning("portal assistant request failed (%s)", type(exc).__name__)
                error = str(exc) if isinstance(exc, RuntimeError) and "not configured" in str(exc) else (
                    "The assistant could not complete this request. Check the bonus service configuration "
                    "and try again."
                )
    return render_template("student/assistant.html", answer=answer, tool_trace=tool_trace,
                           prompt=prompt, error=error)
