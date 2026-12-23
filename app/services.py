"""Domain services for file uploads, pass issuance, QR codes, expiry sync, and seeding."""

from __future__ import annotations

import base64
import calendar
import io
import os
import secrets
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

import qrcode
from PIL import Image, ImageDraw, ImageFont
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import BusPass, BusTicket, Route, User


MAGIC_SIGNATURES = {
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "pdf": (b"%PDF-",),
}


def allowed_file(filename: str, allowed_extensions: set[str]) -> bool:
    """Check whether filename has an allowed extension."""
    if not filename or "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in allowed_extensions


def validate_file_signature(file_storage: FileStorage, ext: str) -> bool:
    """Inspect magic bytes to ensure uploaded file matches its declared extension."""
    head = file_storage.stream.read(16)
    file_storage.stream.seek(0)
    signatures = MAGIC_SIGNATURES.get(ext, ())
    if not head or not signatures:
        return False
    return any(head.startswith(sig) for sig in signatures)


def save_uploaded_document(
    file_storage: FileStorage,
    upload_folder: str,
    allowed_extensions: set[str],
) -> tuple[str, str]:
    """Validate and securely save an uploaded document with a UUID-prefixed name."""
    if not file_storage or not file_storage.filename:
        raise ValueError("Please attach a supporting identity or student document.")

    original_name = secure_filename(file_storage.filename)
    if not allowed_file(original_name, allowed_extensions):
        raise ValueError("Unsupported file type. Allowed formats: PNG, JPG, JPEG, PDF.")

    ext = original_name.rsplit(".", 1)[1].lower()
    if not validate_file_signature(file_storage, ext):
        raise ValueError("The uploaded file content does not match its extension.")

    os.makedirs(upload_folder, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}_{original_name}"
    destination = Path(upload_folder) / stored_name
    file_storage.save(destination)
    return stored_name, original_name


def add_months(start_date: date, months: int) -> date:
    """Add calendar months to a date safely without external dependencies."""
    total_months = start_date.month - 1 + months
    year = start_date.year + total_months // 12
    month = total_months % 12 + 1
    day = min(start_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def compute_validity_dates(duration_months: int, start_date: date | None = None) -> tuple[date, date]:
    """Return (valid_from, valid_until) for the requested pass duration."""
    valid_from = start_date or date.today()
    valid_until = add_months(valid_from, duration_months)
    return valid_from, valid_until


def generate_unique_pass_id() -> str:
    """Generate a unique human-readable bus pass identifier (e.g., BP-2026-A9F2C1)."""
    year = datetime.now(timezone.utc).year
    for _ in range(10):
        suffix = secrets.token_hex(3).upper()
        candidate = f"BP-{year}-{suffix}"
        if not BusPass.query.filter_by(pass_id=candidate).first():
            return candidate
    return f"BP-{year}-{uuid.uuid4().hex[:8].upper()}"


def generate_unique_ticket_id() -> str:
    """Generate a unique human-readable ticket identifier (e.g., TK-2026-A9F2C1)."""
    year = datetime.now(timezone.utc).year
    for _ in range(10):
        suffix = secrets.token_hex(3).upper()
        candidate = f"TK-{year}-{suffix}"
        if not BusTicket.query.filter_by(ticket_id=candidate).first():
            return candidate
    return f"TK-{year}-{uuid.uuid4().hex[:8].upper()}"


def generate_verification_token() -> str:
    """Generate a cryptographic token embedded in QR verification URLs."""
    return secrets.token_urlsafe(32)


def build_qr_payload(pass_id: str, token: str, base_url: str) -> str:
    """Construct the verification URL encoded inside the pass QR code."""
    clean_base = base_url.rstrip("/")
    return f"{clean_base}/verify?pass_id={pass_id}&token={token}"


def generate_qr_data_uri(payload: str) -> str:
    """Generate a base64 PNG data URI for embedding a QR code directly in HTML."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0A192F", back_color="#FFFFFF").convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    """Load a clean TrueType font with graceful fallback to PIL default font."""
    candidates = (
        ["arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"]
        if bold
        else ["arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render_digital_pass_png(bus_pass: BusPass) -> io.BytesIO:
    """Render a high-resolution downloadable PNG digital bus pass card."""
    bus_pass.sync_expiry()
    width, height = 920, 540
    img = Image.new("RGB", (width, height), "#0A192F")
    draw = ImageDraw.Draw(img)

    # Subtle electric blue header gradient band
    for y in range(150):
        ratio = y / 150
        r = int(10 + ratio * 15)
        g = int(25 + ratio * 55)
        b = int(47 + ratio * 130)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Card inner light panel
    draw.rounded_rectangle([(24, 130), (width - 24, height - 24)], radius=20, fill="#F8FAFC")

    # Fonts
    font_brand = _load_font(26, bold=True)
    font_sub = _load_font(15, bold=False)
    font_title = _load_font(28, bold=True)
    font_label = _load_font(14, bold=True)
    font_value = _load_font(20, bold=False)
    font_small = _load_font(14, bold=False)

    # Header Text
    draw.text((38, 34), "CLOUD-BASED BUS PASS SYSTEM", fill="#FFFFFF", font=font_brand)
    draw.text((38, 72), "OFFICIAL DIGITAL TRANSIT CREDENTIAL", fill="#38BDF8", font=font_sub)

    # Status Badge
    status_colors = {
        "active": ("#10B981", "#ECFDF5", "ACTIVE PASS"),
        "expired": ("#F59E0B", "#FFFBEB", "EXPIRED"),
        "revoked": ("#EF4444", "#FEF2F2", "REVOKED"),
    }
    border_col, bg_col, status_label = status_colors.get(
        bus_pass.status, ("#64748B", "#F1F5F9", bus_pass.status.upper())
    )
    draw.rounded_rectangle([(width - 210, 38), (width - 36, 82)], radius=22, fill=bg_col, outline=border_col, width=2)
    draw.text((width - 184, 51), status_label, fill=border_col, font=font_label)

    # Passenger Details
    user = bus_pass.user
    route = bus_pass.route
    draw.text((48, 155), user.full_name, fill="#0F172A", font=font_title)
    draw.text((48, 194), f"{user.institution}  |  {user.department}", fill="#475569", font=font_small)

    draw.line([(48, 226), (600, 226)], fill="#E2E8F0", width=2)

    fields = [
        ("PASS ID", bus_pass.pass_id, 48, 246),
        ("STUDENT / ID NO.", user.student_id, 340, 246),
        ("ASSIGNED ROUTE", f"{route.route_code} - {route.route_name}", 48, 322),
        ("VALID FROM", bus_pass.valid_from.strftime("%d %b %Y"), 48, 398),
        ("VALID UNTIL", bus_pass.valid_until.strftime("%d %b %Y"), 340, 398),
    ]
    for label, val, x, y in fields:
        draw.text((x, y), label, fill="#64748B", font=font_label)
        draw.text((x, y + 22), str(val)[:42], fill="#0F172A", font=font_value)

    # QR Code Box on right
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=7, border=2)
    qr.add_data(bus_pass.qr_code_data)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#0A192F", back_color="#FFFFFF").convert("RGB")
    qr_img = qr_img.resize((220, 220))
    draw.rounded_rectangle([(640, 165), (880, 445)], radius=16, fill="#FFFFFF", outline="#CBD5E1", width=2)
    img.paste(qr_img, (650, 175))
    draw.text((674, 408), "SCAN TO VERIFY", fill="#1E40AF", font=font_label)

    draw.text(
        (48, 476),
        f"Issued on {bus_pass.issued_at.strftime('%d %b %Y')}  |  Verify online at /verify",
        fill="#64748B",
        font=font_small,
    )

    output = io.BytesIO()
    img.save(output, format="PNG")
    output.seek(0)
    return output


def render_ticket_png(ticket: BusTicket) -> io.BytesIO:
    """Render a high-resolution downloadable PNG e-ticket with embedded verification QR."""
    ticket.sync_expiry()
    width, height = 920, 500
    img = Image.new("RGB", (width, height), "#0A192F")
    draw = ImageDraw.Draw(img)

    for y in range(140):
        ratio = y / 140
        r = int(10 + ratio * 15)
        g = int(25 + ratio * 55)
        b = int(47 + ratio * 130)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    draw.rounded_rectangle([(24, 122), (width - 24, height - 24)], radius=20, fill="#F8FAFC")

    font_brand = _load_font(25, bold=True)
    font_sub = _load_font(15, bold=False)
    font_title = _load_font(26, bold=True)
    font_label = _load_font(14, bold=True)
    font_value = _load_font(19, bold=False)
    font_small = _load_font(14, bold=False)

    draw.text((38, 32), "CLOUDBUS ONLINE E-TICKET", fill="#FFFFFF", font=font_brand)
    draw.text((38, 68), "VERIFIED CLOUD TRANSIT TICKET", fill="#38BDF8", font=font_sub)

    status_colors = {
        "active": ("#10B981", "#ECFDF5", "VALID TICKET"),
        "expired": ("#F59E0B", "#FFFBEB", "EXPIRED"),
        "cancelled": ("#EF4444", "#FEF2F2", "CANCELLED"),
    }
    border_col, bg_col, status_label = status_colors.get(
        ticket.status, ("#64748B", "#F1F5F9", ticket.status.upper())
    )
    draw.rounded_rectangle([(width - 210, 36), (width - 36, 80)], radius=22, fill=bg_col, outline=border_col, width=2)
    draw.text((width - 184, 49), status_label, fill=border_col, font=font_label)

    user = ticket.user
    route = ticket.route
    draw.text((48, 146), user.full_name, fill="#0F172A", font=font_title)
    draw.text((48, 184), f"Trip: {ticket.trip_type_label}  |  Passengers: {ticket.passenger_count}", fill="#475569", font=font_small)
    draw.line([(48, 214), (600, 214)], fill="#E2E8F0", width=2)

    fields = [
        ("TICKET ID", ticket.ticket_id, 48, 232),
        ("TRAVEL DATE", ticket.travel_date.strftime("%d %b %Y"), 340, 232),
        ("ROUTE", f"{route.route_code} - {route.route_name}", 48, 306),
        ("TOTAL FARE PAID", f"INR {ticket.total_fare:.2f}", 48, 380),
        ("ACCOUNT ID", user.student_id, 340, 380),
    ]
    for label, val, x, y in fields:
        draw.text((x, y), label, fill="#64748B", font=font_label)
        draw.text((x, y + 22), str(val)[:42], fill="#0F172A", font=font_value)

    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=7, border=2)
    qr.add_data(ticket.qr_code_data)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#0A192F", back_color="#FFFFFF").convert("RGB").resize((210, 210))
    draw.rounded_rectangle([(645, 150), (875, 420)], radius=16, fill="#FFFFFF", outline="#CBD5E1", width=2)
    img.paste(qr_img, (655, 160))
    draw.text((674, 385), "SCAN TO VERIFY", fill="#1E40AF", font=font_label)

    output = io.BytesIO()
    img.save(output, format="PNG")
    output.seek(0)
    return output


def sync_expired_passes(user_id: int | None = None) -> int:
    """Update any active passes and tickets past validity date to expired."""
    today = date.today()
    pass_query = BusPass.query.filter(BusPass.status == "active", BusPass.valid_until < today)
    ticket_query = BusTicket.query.filter(BusTicket.status == "active", BusTicket.travel_date < today)
    if user_id is not None:
        pass_query = pass_query.filter(BusPass.user_id == user_id)
        ticket_query = ticket_query.filter(BusTicket.user_id == user_id)
    expired_passes = pass_query.all()
    expired_tickets = ticket_query.all()
    for bus_pass in expired_passes:
        bus_pass.status = "expired"
    for ticket in expired_tickets:
        ticket.status = "expired"
    if expired_passes or expired_tickets:
        db.session.commit()
    return len(expired_passes) + len(expired_tickets)


def seed_initial_data(app) -> None:
    """Populate default transit routes and initial admin account if missing."""
    if Route.query.count() == 0:
        default_routes = [
            Route(
                route_code="R-101",
                route_name="Central Station - University Campus",
                origin="Central Railway Station",
                destination="Main University Campus",
                distance_km=14.5,
                monthly_fare=450.00,
            ),
            Route(
                route_code="R-102",
                route_name="North Gate - Engineering Block",
                origin="North City Terminal",
                destination="Engineering Campus",
                distance_km=11.0,
                monthly_fare=380.00,
            ),
            Route(
                route_code="R-204",
                route_name="Metro Hub - Tech Park Express",
                origin="City Metro Hub",
                destination="Innovation Tech Park",
                distance_km=18.2,
                monthly_fare=550.00,
            ),
            Route(
                route_code="R-305",
                route_name="West Suburb - City Center",
                origin="West Suburb Bus Stand",
                destination="Downtown Civic Center",
                distance_km=16.0,
                monthly_fare=500.00,
            ),
            Route(
                route_code="R-408",
                route_name="East Hostel Zone - Science Square",
                origin="East Student Hostels",
                destination="Science Square",
                distance_km=8.5,
                monthly_fare=300.00,
            ),
        ]
        db.session.add_all(default_routes)
        db.session.commit()

    admin_email = app.config["ADMIN_EMAIL"].strip().lower()
    if not User.query.filter_by(email=admin_email).first():
        admin = User(
            full_name=app.config["ADMIN_NAME"],
            email=admin_email,
            phone="+10000000000",
            student_id="ADMIN-001",
            institution="Cloud Transit Authority",
            department="Administration",
            role="admin",
            is_active_account=True,
        )
        admin.set_password(app.config["ADMIN_PASSWORD"])
        db.session.add(admin)
        db.session.commit()
