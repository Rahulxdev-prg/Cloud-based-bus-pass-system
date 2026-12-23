"""End-to-end integration tests for the Cloud-Based Bus Pass System."""

from __future__ import annotations

import io
import re
from datetime import date, timedelta

import pytest
from PIL import Image

from app import create_app
from app.extensions import db
from app.models import BusPass, BusPassApplication, BusTicket, Route, User


@pytest.fixture()
def app_ctx(tmp_path):
    """Create an isolated Flask app and in-memory SQLite database per test."""
    app = create_app("testing")
    app.config["UPLOAD_FOLDER"] = str(tmp_path / "uploads")

    with app.app_context():
        db.drop_all()
        db.create_all()

        route = Route(
            route_code="R-101",
            route_name="Central Station - Campus",
            origin="Central Station",
            destination="University Campus",
            distance_km=12.0,
            monthly_fare=400.00,
            is_active=True,
        )
        admin = User(
            full_name="Test Admin",
            email="admin@test.edu",
            phone="+919999999999",
            student_id="ADMIN-1",
            institution="Transit Authority",
            department="Admin",
            role="admin",
            is_active_account=True,
        )
        admin.set_password("AdminPass123!")

        db.session.add_all([route, admin])
        db.session.commit()
        yield app
        db.session.remove()


@pytest.fixture()
def client(app_ctx):
    """Return a Flask test client."""
    return app_ctx.test_client()


def _extract_csrf(html_bytes: bytes) -> str:
    """Extract CSRF token from rendered HTML form."""
    text = html_bytes.decode("utf-8")
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', text)
    assert match, "CSRF token not found in HTML response"
    return match.group(1)


def _sample_png_bytes() -> io.BytesIO:
    """Create a valid in-memory PNG image for upload tests."""
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), color="#2563EB").save(buf, format="PNG")
    buf.seek(0)
    return buf


def _register_and_login_student(client, email="student@test.edu", student_id="CSE202601"):
    """Helper to register a student account and sign in."""
    reg_page = client.get("/register")
    csrf = _extract_csrf(reg_page.data)
    res = client.post(
        "/register",
        data={
            "csrf_token": csrf,
            "full_name": "Riya Patel",
            "email": email,
            "phone": "+919876543210",
            "student_id": student_id,
            "institution": "ABC Engineering College",
            "department": "Computer Science",
            "password": "StrongPass123!",
            "confirm_password": "StrongPass123!",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Account created successfully" in res.data

    login_page = client.get("/login")
    csrf = _extract_csrf(login_page.data)
    login_res = client.post(
        "/login",
        data={"csrf_token": csrf, "email": email, "password": "StrongPass123!"},
        follow_redirects=True,
    )
    assert login_res.status_code == 200
    assert b"Riya Patel" in login_res.data


def _login_admin(client):
    """Helper to sign in as the seeded admin."""
    login_page = client.get("/login")
    csrf = _extract_csrf(login_page.data)
    res = client.post(
        "/login",
        data={"csrf_token": csrf, "email": "admin@test.edu", "password": "AdminPass123!"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Administrator Control Center" in res.data


def test_landing_and_health(client):
    """Landing page and cloud health endpoint respond cleanly."""
    res = client.get("/")
    assert res.status_code == 200
    assert b"CloudBus Pass" in res.data

    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json() == {"status": "ok", "database": "connected"}


def test_csrf_protection_enforced(client):
    """POST requests without a CSRF token are rejected with 400."""
    res = client.post("/login", data={"email": "admin@test.edu", "password": "AdminPass123!"})
    assert res.status_code == 400


def test_rbac_blocks_student_from_admin(client, app_ctx):
    """Students cannot access the Admin Dashboard (403 Forbidden)."""
    _register_and_login_student(client)
    res = client.get("/admin/")
    assert res.status_code == 403

    with app_ctx.app_context():
        student = User.query.filter_by(email="student@test.edu").first()
        assert student.password_hash != "StrongPass123!"
        assert student.check_password("StrongPass123!")


def test_full_application_approval_pass_download_and_qr_verification(client, app_ctx):
    """Student applies, admin approves, PNG pass downloads, and QR/API verification works."""
    _register_and_login_student(client)

    with app_ctx.app_context():
        route_id = Route.query.first().id

    # Reject invalid spoofed file extension
    apply_page = client.get("/apply")
    csrf = _extract_csrf(apply_page.data)
    bad_upload = client.post(
        "/apply",
        data={
            "csrf_token": csrf,
            "applicant_name": "Riya Patel",
            "phone": "+919876543210",
            "address": "Hostel Block B, Room 214",
            "emergency_contact": "Parent - +919811112222",
            "route_id": route_id,
            "duration_months": 3,
            "document": (io.BytesIO(b"not a real png"), "fake.png"),
        },
        content_type="multipart/form-data",
    )
    assert bad_upload.status_code == 400

    # Submit valid application
    apply_page = client.get("/apply")
    csrf = _extract_csrf(apply_page.data)
    good_upload = client.post(
        "/apply",
        data={
            "csrf_token": csrf,
            "applicant_name": "Riya Patel",
            "phone": "+919876543210",
            "address": "Hostel Block B, Room 214",
            "emergency_contact": "Parent - +919811112222",
            "route_id": route_id,
            "duration_months": 3,
            "document": (_sample_png_bytes(), "student_id.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert good_upload.status_code == 200
    assert b"submitted successfully" in good_upload.data

    # Logout student
    dash_csrf = _extract_csrf(good_upload.data)
    client.post("/logout", data={"csrf_token": dash_csrf}, follow_redirects=True)

    # Login admin and approve
    _login_admin(client)
    admin_page = client.get("/admin/")
    admin_csrf = _extract_csrf(admin_page.data)

    with app_ctx.app_context():
        application = BusPassApplication.query.first()
        app_id = application.id

    approve_res = client.post(
        f"/admin/applications/{app_id}/approve",
        data={"csrf_token": admin_csrf},
        follow_redirects=True,
    )
    assert approve_res.status_code == 200
    assert b"approved!" in approve_res.data

    with app_ctx.app_context():
        bus_pass = BusPass.query.filter_by(application_id=app_id).first()
        assert bus_pass is not None
        assert bus_pass.status == "active"
        pass_id = bus_pass.pass_id
        token = bus_pass.verification_token

    # Verify via QR URL & API
    verify_html = client.get(f"/verify?pass_id={pass_id}&token={token}")
    assert verify_html.status_code == 200
    assert b"VALID &amp; ACTIVE BUS PASS" in verify_html.data
    assert b"QR Signature Verified" in verify_html.data

    tampered = client.get(f"/verify?pass_id={pass_id}&token=wrong-token")
    assert tampered.status_code == 200
    assert b"INVALID PASS" in tampered.data

    api_res = client.get(f"/api/verify?pass_id={pass_id}&token={token}")
    assert api_res.status_code == 200
    assert api_res.get_json()["result"] == "valid"

    # Download PNG card as admin (authorized)
    png_res = client.get(f"/pass/{pass_id}/download")
    assert png_res.status_code == 200
    assert png_res.mimetype == "image/png"
    assert png_res.data.startswith(b"\x89PNG")

    # Test automatic expiry handling
    with app_ctx.app_context():
        bp = BusPass.query.filter_by(pass_id=pass_id).first()
        bp.valid_until = date.today() - timedelta(days=1)
        db.session.commit()

    expired_api = client.get(f"/api/verify?pass_id={pass_id}")
    assert expired_api.status_code == 200
    assert expired_api.get_json()["result"] == "expired"


def test_admin_rejection_and_user_suspension(client, app_ctx):
    """Admin can reject applications with remarks and suspend student accounts."""
    _register_and_login_student(client, email="alex@test.edu", student_id="CSE202699")

    with app_ctx.app_context():
        route_id = Route.query.first().id
        student = User.query.filter_by(email="alex@test.edu").first()
        student_id = student.id

    apply_page = client.get("/apply")
    csrf = _extract_csrf(apply_page.data)
    client.post(
        "/apply",
        data={
            "csrf_token": csrf,
            "applicant_name": "Alex",
            "phone": "+919876543210",
            "address": "City Center Road",
            "emergency_contact": "Guardian - +919800001111",
            "route_id": route_id,
            "duration_months": 1,
            "document": (_sample_png_bytes(), "id.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    dash = client.get("/dashboard")
    client.post("/logout", data={"csrf_token": _extract_csrf(dash.data)})

    _login_admin(client)
    admin_page = client.get("/admin/")
    admin_csrf = _extract_csrf(admin_page.data)

    with app_ctx.app_context():
        app_id = BusPassApplication.query.first().id

    rej_res = client.post(
        f"/admin/applications/{app_id}/reject",
        data={"csrf_token": admin_csrf, "remarks": "Blurry ID card"},
        follow_redirects=True,
    )
    assert rej_res.status_code == 200
    assert b"has been rejected" in rej_res.data

    # Suspend user
    sus_res = client.post(
        f"/admin/users/{student_id}/toggle-status",
        data={"csrf_token": admin_csrf},
        follow_redirects=True,
    )
    assert b"suspended" in sus_res.data

    client.post("/logout", data={"csrf_token": _extract_csrf(sus_res.data)})
    login_page = client.get("/login")
    blocked = client.post(
        "/login",
        data={"csrf_token": _extract_csrf(login_page.data), "email": "alex@test.edu", "password": "StrongPass123!"},
    )
    assert blocked.status_code == 403


def test_online_ticket_booking_pricing_anti_theft_and_verification(client, app_ctx):
    """Test instant online ticket booking, authoritative pricing, ownership checks, PNG download, and QR check."""
    _register_and_login_student(client, email="rider1@test.edu", student_id="CSE202611")

    with app_ctx.app_context():
        route = Route.query.first()
        route_id = route.id
        expected_unit, expected_total = route.calculate_ticket_fare("round_trip", 2)

    book_page = client.get("/book-ticket")
    assert book_page.status_code == 200
    csrf = _extract_csrf(book_page.data)

    res = client.post(
        "/book-ticket",
        data={
            "csrf_token": csrf,
            "route_id": route_id,
            "travel_date": date.today().isoformat(),
            "trip_type": "round_trip",
            "passenger_count": 2,
            # Attempt client-side fare tampering (must be ignored by server)
            "total_fare": "0.01",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"booked successfully" in res.data

    with app_ctx.app_context():
        ticket = BusTicket.query.first()
        assert ticket is not None
        assert ticket.total_fare == expected_total
        assert ticket.unit_fare == expected_unit
        ticket_id = ticket.ticket_id
        token = ticket.verification_token

    # Verify PNG download & QR verification
    png_res = client.get(f"/tickets/{ticket_id}/download")
    assert png_res.status_code == 200
    assert png_res.mimetype == "image/png"
    assert png_res.data.startswith(b"\x89PNG")

    verify_api = client.get(f"/api/verify?pass_id={ticket_id}&token={token}")
    assert verify_api.status_code == 200
    assert verify_api.get_json()["result"] == "valid"
    assert verify_api.get_json()["kind"] == "ticket"

    # Anti-theft check: another student cannot view or download rider1's ticket
    dash = client.get("/dashboard")
    client.post("/logout", data={"csrf_token": _extract_csrf(dash.data)})
    _register_and_login_student(client, email="rider2@test.edu", student_id="CSE202622")

    stolen_view = client.get(f"/tickets/{ticket_id}")
    assert stolen_view.status_code == 403
    stolen_dl = client.get(f"/tickets/{ticket_id}/download")
    assert stolen_dl.status_code == 403
