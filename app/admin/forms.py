from flask_wtf import FlaskForm
from wtforms import IntegerField, SelectField, StringField, TextAreaField
from wtforms.validators import DataRequired, Email, Length, NumberRange, Optional, Regexp


class ServerForm(FlaskForm):
    name = StringField("Server name", validators=[DataRequired(), Length(max=120)])
    cpu_cores = IntegerField("CPU cores", validators=[DataRequired(), NumberRange(min=1, max=512)])
    ram_gb = IntegerField("RAM (GB)", validators=[DataRequired(), NumberRange(min=1, max=4096)])
    storage_gb = IntegerField("Storage (GB)", validators=[DataRequired(), NumberRange(min=1, max=100000)])
    operating_system = StringField("Operating system", validators=[DataRequired(), Length(max=80)])
    description = TextAreaField("Description", validators=[Optional(), Length(max=2000)])
    status = SelectField(
        "Status",
        choices=[("available", "Available"), ("busy", "Busy"), ("maintenance", "Maintenance")],
        validators=[DataRequired(), Regexp(r"^(available|busy|maintenance)$")],
    )


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class StudentCreateForm(FlaskForm):
    name = StringField("Full name", filters=[_strip], validators=[DataRequired(), Length(min=2, max=120)])
    email = StringField("Email address", filters=[_strip], validators=[DataRequired(), Email(), Length(max=255)])
