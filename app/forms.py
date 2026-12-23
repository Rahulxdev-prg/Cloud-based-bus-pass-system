"""WTForms definitions with strict server-side input validation."""

from __future__ import annotations

from datetime import date

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, FileRequired
from wtforms import (
    BooleanField,
    DateField,
    DecimalField,
    IntegerField,
    PasswordField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Email, EqualTo, Length, NumberRange, Regexp, ValidationError

from app.models import User


PHONE_REGEX = r"^[+\d][\d\s\-()]{7,20}$"


class RegisterForm(FlaskForm):
    """Student / passenger account registration form."""

    full_name = StringField(
        "Full Name",
        validators=[DataRequired(), Length(min=2, max=120)],
    )
    email = StringField(
        "Email Address",
        validators=[DataRequired(), Email(), Length(max=160)],
    )
    phone = StringField(
        "Phone Number",
        validators=[
            DataRequired(),
            Regexp(PHONE_REGEX, message="Enter a valid phone number (8-20 digits)."),
        ],
    )
    student_id = StringField(
        "Student / Passenger ID",
        validators=[DataRequired(), Length(min=3, max=60)],
    )
    institution = StringField(
        "Institution / Organization",
        validators=[DataRequired(), Length(min=2, max=160)],
    )
    department = StringField(
        "Department / Course",
        validators=[DataRequired(), Length(min=2, max=120)],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(), Length(min=8, max=128, message="Password must be at least 8 characters.")],
    )
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[DataRequired(), EqualTo("password", message="Passwords must match.")],
    )
    submit = SubmitField("Create Account")

    def validate_email(self, field):
        if User.query.filter_by(email=field.data.strip().lower()).first():
            raise ValidationError("An account with this email address already exists.")

    def validate_student_id(self, field):
        if User.query.filter_by(student_id=field.data.strip().upper()).first():
            raise ValidationError("This Student / Passenger ID is already registered.")


class LoginForm(FlaskForm):
    """User login form."""

    email = StringField(
        "Email Address",
        validators=[DataRequired(), Email(), Length(max=160)],
    )
    password = PasswordField("Password", validators=[DataRequired()])
    remember_me = BooleanField("Keep me signed in")
    submit = SubmitField("Sign In")


class BusPassApplicationForm(FlaskForm):
    """Bus pass application submission form."""

    applicant_name = StringField(
        "Full Name",
        validators=[DataRequired(), Length(min=2, max=120)],
    )
    phone = StringField(
        "Phone Number",
        validators=[
            DataRequired(),
            Regexp(PHONE_REGEX, message="Enter a valid phone number (8-20 digits)."),
        ],
    )
    address = StringField(
        "Residential Address",
        validators=[DataRequired(), Length(min=5, max=255)],
    )
    emergency_contact = StringField(
        "Emergency Contact Name & Phone",
        validators=[DataRequired(), Length(min=5, max=120)],
    )
    route_id = SelectField("Select Bus Route", coerce=int, validators=[DataRequired()])
    duration_months = SelectField(
        "Pass Duration",
        coerce=int,
        choices=[
            (1, "1 Month — Monthly Pass (Standard)"),
            (3, "3 Months — Quarterly Pass (5% Off)"),
            (6, "6 Months — Semester Pass (10% Off)"),
            (12, "12 Months — Annual Pass (15% Off)"),
        ],
        validators=[DataRequired()],
    )
    document = FileField(
        "Student ID / Address Proof (PNG, JPG, PDF — Max 5MB)",
        validators=[
            FileRequired(message="Please upload your Student ID or proof document."),
            FileAllowed(["png", "jpg", "jpeg", "pdf"], "Only PNG, JPG, JPEG, or PDF files are allowed."),
        ],
    )
    submit = SubmitField("Submit Bus Pass Application")


class RouteForm(FlaskForm):
    """Admin form to add a new transit route."""

    route_code = StringField("Route Code", validators=[DataRequired(), Length(min=2, max=30)])
    route_name = StringField("Route Name", validators=[DataRequired(), Length(min=3, max=160)])
    origin = StringField("Origin Stop", validators=[DataRequired(), Length(min=2, max=120)])
    destination = StringField("Destination Stop", validators=[DataRequired(), Length(min=2, max=120)])
    distance_km = DecimalField("Distance (km)", validators=[DataRequired(), NumberRange(min=0.5, max=500)])
    monthly_fare = DecimalField("Monthly Fare", validators=[DataRequired(), NumberRange(min=10, max=50000)])
    submit = SubmitField("Add Route")


class AdminReviewForm(FlaskForm):
    """Admin approval/rejection remarks form."""

    remarks = TextAreaField("Admin Remarks (Optional)", validators=[Length(max=500)])


class TicketBookingForm(FlaskForm):
    """Instant online single/day bus ticket booking form."""

    route_id = SelectField("Select Bus Route", coerce=int, validators=[DataRequired()])
    travel_date = DateField("Travel Date", default=date.today, validators=[DataRequired()])
    trip_type = SelectField(
        "Ticket Type",
        choices=[
            ("one_way", "One-Way Single Trip"),
            ("round_trip", "Round-Trip (10% Savings)"),
            ("day_pass", "Unlimited Day Pass"),
        ],
        validators=[DataRequired()],
    )
    passenger_count = IntegerField(
        "Passengers (1-5)",
        default=1,
        validators=[DataRequired(), NumberRange(min=1, max=5, message="Book between 1 and 5 passengers per ticket.")],
    )
    submit = SubmitField("Book & Issue QR Ticket")

    def validate_travel_date(self, field):
        if field.data and field.data < date.today():
            raise ValidationError("Travel date cannot be in the past.")
