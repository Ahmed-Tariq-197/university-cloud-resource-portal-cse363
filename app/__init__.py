import os

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_login import current_user, logout_user

from app.extensions import csrf, db, login_manager, migrate

# Known development placeholders: never acceptable for a real deployment.
INSECURE_SECRET_KEYS = {"", "dev-only-insecure-key", "change-me-to-a-long-random-string"}


def _validate_startup_config(app):
    """Fail loudly at startup on unsafe production configuration.

    - SECRET_KEY: required outside debug/test contexts; the value is never
      printed, only its presence/validity is reported.
    - STORAGE_BACKEND=s3: S3_BUCKET must be configured, otherwise every
      upload would crash mid-request with a raw boto error.
    """
    if not app.config.get("TESTING") and not app.debug:
        if app.config.get("SECRET_KEY") in INSECURE_SECRET_KEYS:
            raise RuntimeError(
                "SECRET_KEY is missing or still uses a development default. "
                "Set a long random SECRET_KEY in .env (see .env.example) or run "
                "with FLASK_DEBUG=1 for local development."
            )
    if app.config.get("STORAGE_BACKEND") == "s3" and not app.config.get("S3_BUCKET"):
        raise RuntimeError("STORAGE_BACKEND=s3 requires S3_BUCKET to be set.")


def create_app(config_class=None):
    app = Flask(__name__, instance_relative_config=True)

    if config_class is not None:
        app.config.from_object(config_class)
    else:
        app.config.from_object("config.Config")

    _validate_startup_config(app)

    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    from app.models.user import User

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    from app import cli

    cli.register(app)

    from app.auth.routes import bp as auth_bp
    from app.student.routes import bp as student_bp
    from app.admin.routes import bp as admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(admin_bp)

    @app.before_request
    def _enforce_account_guards():
        if request.endpoint in {"static", "healthz"}:
            return None
        if current_user.is_authenticated:
            if not current_user.is_active:
                logout_user()
                flash("Your account has been deactivated. Please contact an administrator.", "danger")
                return redirect(url_for("auth.login"))
            if current_user.must_change_password and request.endpoint not in {
                "auth.change_password",
                "auth.logout",
            }:
                flash("You must change your temporary password before continuing.", "warning")
                return redirect(url_for("auth.change_password"))
        return None

    @app.template_filter("badge_class")
    def badge_class(status):
        return {
            "pending": "warning",
            "approved": "success",
            "rejected": "danger",
            "cancelled": "secondary",
            "available": "success",
            "busy": "warning",
            "maintenance": "secondary",
            "active": "success",
            "inactive": "secondary",
        }.get(status, "secondary")

    @app.route("/healthz")
    def healthz():
        # Container healthcheck endpoint: verifies DB connectivity too.
        try:
            db.session.execute(db.text("SELECT 1"))
            return {"status": "ok"}, 200
        except Exception:
            return {"status": "database unavailable"}, 503

    @app.route("/")
    def index():
        if not current_user.is_authenticated:
            return render_template("landing.html")
        if current_user.is_admin:
            from flask import redirect, url_for

            return redirect(url_for("admin.dashboard"))
        from flask import redirect, url_for

        return redirect(url_for("student.dashboard"))

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(e):
        # Generic message only; never leak internals or credentials.
        return render_template("errors/500.html"), 500

    return app
