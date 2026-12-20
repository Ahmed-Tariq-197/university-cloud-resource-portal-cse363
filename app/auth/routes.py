from flask import Blueprint, current_app, flash, redirect, render_template, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.auth.forms import ChangePasswordForm, LoginForm
from app.extensions import db

bp = Blueprint("auth", __name__)


@bp.route("/login", methods=["GET", "POST"])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        from app.models import User

        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()
        # Identical message for unknown email and wrong password (no user enumeration).
        if user is None or not user.check_password(form.password.data):
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html", form=form), 401
        if not user.is_active:
            flash("This account has been deactivated. Please contact an administrator.", "danger")
            return render_template("auth/login.html", form=form), 403
        login_user(user)
        session.permanent = True
        if user.must_change_password:
            flash("Please set a new personal password before continuing.", "warning")
            return redirect(url_for("auth.change_password"))
        flash(f"Welcome back, {user.name}.", "success")
        return redirect(url_for("admin.dashboard") if user.is_admin else url_for("student.dashboard"))
    return render_template("auth/login.html", form=form)


@bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    form = ChangePasswordForm()
    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            flash("Current password is incorrect.", "danger")
            return render_template("auth/change_password.html", form=form), 401
        if form.new_password.data == form.current_password.data:
            flash("Your new password must be different from your temporary password.", "warning")
            return render_template("auth/change_password.html", form=form), 400
        current_user.set_password(form.new_password.data)
        current_user.must_change_password = False
        db.session.commit()
        current_app.logger.info("user_id=%s completed password change", current_user.id)
        flash("Password updated successfully.", "success")
        return redirect(url_for("admin.dashboard") if current_user.is_admin else url_for("student.dashboard"))
    return render_template("auth/change_password.html", form=form)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
