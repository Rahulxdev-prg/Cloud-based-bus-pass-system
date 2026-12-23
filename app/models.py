"""SQLAlchemy database models for the Cloud-Based Bus Pass System."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    """Registered student, passenger, or administrator account."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(160), unique=True, nullable=False, index=True)
    phone = db.Column(db.String(25), nullable=False)
    student_id = db.Column(db.String(60), unique=True, nullable=False, index=True)
    institution = db.Column(db.String(160), nullable=False)
    department = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="student")
    is_active_account = db.Column("is_active", db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    applications = db.relationship(
        "BusPassApplication",
        foreign_keys="BusPassApplication.user_id",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )
    passes = db.relationship(
        "BusPass",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    @property
    def is_active(self) -> bool:
        """Flask-Login active flag tied to database status."""
        return bool(self.is_active_account)

    @property
    def is_admin(self) -> bool:
        """Return True if user holds administrator privileges."""
        return self.role == "admin"

    def set_password(self, password: str) -> None:
        """Hash and store password securely using Werkzeug."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verify plaintext password against stored hash."""
        return check_password_hash(self.password_hash, password)

    def __repr__(self) -> str:
        return f"<User {self.email} ({self.role})>"


class Route(db.Model):
    """Transit route catalog available for bus pass applications."""

    __tablename__ = "routes"

    id = db.Column(db.Integer, primary_key=True)
    route_code = db.Column(db.String(30), unique=True, nullable=False)
    route_name = db.Column(db.String(160), nullable=False)
    origin = db.Column(db.String(120), nullable=False)
    destination = db.Column(db.String(120), nullable=False)
    distance_km = db.Column(db.Numeric(6, 2), nullable=False, default=Decimal("10.00"))
    monthly_fare = db.Column(db.Numeric(8, 2), nullable=False, default=Decimal("350.00"))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    applications = db.relationship("BusPassApplication", back_populates="route", lazy="dynamic")
    passes = db.relationship("BusPass", back_populates="route", lazy="dynamic")
    tickets = db.relationship("BusTicket", back_populates="route", lazy="dynamic")

    def calculate_fare(self, duration_months: int) -> Decimal:
        """Compute discounted pass fare server-side based on duration in months."""
        discounts = {
            1: Decimal("1.00"),
            3: Decimal("0.95"),
            6: Decimal("0.90"),
            12: Decimal("0.85"),
        }
        multiplier = discounts.get(duration_months, Decimal("1.00"))
        total = Decimal(self.monthly_fare) * Decimal(duration_months) * multiplier
        return total.quantize(Decimal("0.01"))

    def calculate_ticket_fare(self, trip_type: str, passenger_count: int) -> tuple[Decimal, Decimal]:
        """Compute authoritative single/day ticket (unit_fare, total_fare) server-side."""
        base_single = (Decimal(self.monthly_fare) / Decimal("25")).quantize(Decimal("0.01"))
        multipliers = {
            "one_way": Decimal("1.00"),
            "round_trip": Decimal("1.80"),
            "day_pass": Decimal("2.20"),
        }
        if trip_type not in multipliers:
            raise ValueError("Invalid trip type.")
        if passenger_count < 1 or passenger_count > 5:
            raise ValueError("Passenger count must be between 1 and 5.")
        unit_fare = (base_single * multipliers[trip_type]).quantize(Decimal("0.01"))
        total_fare = (unit_fare * Decimal(passenger_count)).quantize(Decimal("0.01"))
        return unit_fare, total_fare

    def __repr__(self) -> str:
        return f"<Route {self.route_code}: {self.route_name}>"


class BusPassApplication(db.Model):
    """Submitted bus pass application awaiting or completed admin review."""

    __tablename__ = "bus_pass_applications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    route_id = db.Column(db.Integer, db.ForeignKey("routes.id", ondelete="RESTRICT"), nullable=False)
    applicant_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(25), nullable=False)
    address = db.Column(db.String(255), nullable=False)
    emergency_contact = db.Column(db.String(120), nullable=False)
    duration_months = db.Column(db.Integer, nullable=False)
    calculated_fare = db.Column(db.Numeric(8, 2), nullable=False)
    document_filename = db.Column(db.String(255), nullable=False)
    document_original_name = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    admin_remarks = db.Column(db.String(500))
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    user = db.relationship("User", foreign_keys=[user_id], back_populates="applications")
    reviewer = db.relationship("User", foreign_keys=[reviewed_by])
    route = db.relationship("Route", back_populates="applications")
    bus_pass = db.relationship("BusPass", back_populates="application", uselist=False, cascade="all, delete-orphan")

    @property
    def duration_label(self) -> str:
        """Human-friendly label for duration months."""
        labels = {
            1: "1 Month (Monthly)",
            3: "3 Months (Quarterly)",
            6: "6 Months (Semester)",
            12: "12 Months (Annual)",
        }
        return labels.get(self.duration_months, f"{self.duration_months} Months")

    def __repr__(self) -> str:
        return f"<BusPassApplication #{self.id} {self.status}>"


class BusPass(db.Model):
    """Issued digital bus pass with unique ID, QR payload, and validity window."""

    __tablename__ = "bus_passes"

    id = db.Column(db.Integer, primary_key=True)
    pass_id = db.Column(db.String(32), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    application_id = db.Column(
        db.Integer,
        db.ForeignKey("bus_pass_applications.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    route_id = db.Column(db.Integer, db.ForeignKey("routes.id", ondelete="RESTRICT"), nullable=False)
    verification_token = db.Column(db.String(128), unique=True, nullable=False)
    valid_from = db.Column(db.Date, nullable=False)
    valid_until = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="active")
    qr_code_data = db.Column(db.Text, nullable=False)
    issued_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="passes")
    application = db.relationship("BusPassApplication", back_populates="bus_pass")
    route = db.relationship("Route", back_populates="passes")
    verification_logs = db.relationship("VerificationLog", back_populates="bus_pass", lazy="dynamic")

    def sync_expiry(self) -> str:
        """Automatically transition active passes past valid_until to expired."""
        if self.status == "active" and self.valid_until < date.today():
            self.status = "expired"
        return self.status

    @property
    def days_remaining(self) -> int:
        """Return remaining valid days, or 0 if expired/revoked."""
        self.sync_expiry()
        if self.status != "active":
            return 0
        delta = (self.valid_until - date.today()).days
        return max(delta, 0)

    @property
    def total_days(self) -> int:
        """Return total duration of the pass in days."""
        return max((self.valid_until - self.valid_from).days, 1)

    @property
    def progress_percent(self) -> int:
        """Percentage of validity remaining for dashboard progress indicators."""
        if self.status != "active":
            return 0
        pct = int((self.days_remaining / self.total_days) * 100)
        return max(0, min(100, pct))

    def __repr__(self) -> str:
        return f"<BusPass {self.pass_id} ({self.status})>"


class VerificationLog(db.Model):
    """Audit trail of QR / Pass ID verification checks."""

    __tablename__ = "verification_logs"

    id = db.Column(db.Integer, primary_key=True)
    pass_id = db.Column(db.String(32), nullable=False, index=True)
    bus_pass_id = db.Column(db.Integer, db.ForeignKey("bus_passes.id", ondelete="SET NULL"))
    verified_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    verification_result = db.Column(db.String(30), nullable=False)
    notes = db.Column(db.String(255))
    verified_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    bus_pass = db.relationship("BusPass", back_populates="verification_logs")
    verifier = db.relationship("User", foreign_keys=[verified_by])

    def __repr__(self) -> str:
        return f"<VerificationLog {self.pass_id}: {self.verification_result}>"


class BusTicket(db.Model):
    """Instantly booked online bus ticket stored in cloud DB to prevent loss, theft, or mispricing."""

    __tablename__ = "bus_tickets"

    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.String(32), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    route_id = db.Column(db.Integer, db.ForeignKey("routes.id", ondelete="RESTRICT"), nullable=False)
    travel_date = db.Column(db.Date, nullable=False)
    trip_type = db.Column(db.String(20), nullable=False)
    passenger_count = db.Column(db.Integer, nullable=False, default=1)
    unit_fare = db.Column(db.Numeric(8, 2), nullable=False)
    total_fare = db.Column(db.Numeric(8, 2), nullable=False)
    verification_token = db.Column(db.String(128), unique=True, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="active")
    qr_code_data = db.Column(db.Text, nullable=False)
    booked_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    user = db.relationship("User")
    route = db.relationship("Route", back_populates="tickets")

    @property
    def trip_type_label(self) -> str:
        """Human-friendly trip label."""
        labels = {
            "one_way": "One-Way Single Trip",
            "round_trip": "Round-Trip (10% Savings)",
            "day_pass": "Unlimited Day Pass",
        }
        return labels.get(self.trip_type, self.trip_type)

    def sync_expiry(self) -> str:
        """Automatically transition active tickets past travel_date to expired."""
        if self.status == "active" and self.travel_date < date.today():
            self.status = "expired"
        return self.status

    def __repr__(self) -> str:
        return f"<BusTicket {self.ticket_id} ({self.status})>"
