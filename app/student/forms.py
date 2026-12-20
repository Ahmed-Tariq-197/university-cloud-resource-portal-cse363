from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed
from wtforms import DateTimeLocalField, FileField, SelectField, StringField, TextAreaField
from wtforms.validators import DataRequired, Length, Optional


class BookingForm(FlaskForm):
    server_id = SelectField("Server", coerce=int, validators=[DataRequired()])
    start_time = DateTimeLocalField("Start time (UTC)", format="%Y-%m-%dT%H:%M", validators=[DataRequired()])
    end_time = DateTimeLocalField("End time (UTC)", format="%Y-%m-%dT%H:%M", validators=[DataRequired()])
    purpose = TextAreaField("Purpose", validators=[DataRequired(), Length(max=2000)])
    attachment = FileField(
        "Requirements document (optional)",
        validators=[Optional(), FileAllowed(["pdf", "txt", "csv", "png", "jpg"], "Allowed types: pdf, txt, csv, png, jpg.")],
    )
