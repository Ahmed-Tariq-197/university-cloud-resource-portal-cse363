from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField
from wtforms.validators import DataRequired, Email, EqualTo, Length, ValidationError


class LoginForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=255)])
    password = PasswordField("Password", validators=[DataRequired(), Length(max=256)])


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField(
        "Current temporary password",
        validators=[DataRequired(), Length(max=256)],
    )
    new_password = PasswordField(
        "New password",
        validators=[
            DataRequired(),
            Length(min=8, max=256, message="New password must be at least 8 characters long."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[
            DataRequired(),
            EqualTo("new_password", message="New password and confirmation must match."),
        ],
    )

    def validate_new_password(self, field):
        val = field.data or ""
        if not val.strip() or not any(ch.isalpha() for ch in val) or not any(ch.isdigit() for ch in val):
            raise ValidationError("Password must include at least one letter and one number.")
