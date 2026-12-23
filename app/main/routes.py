"""Public, student dashboard, bus pass application, digital pass, and verification routes."""

from __future__ import annotations

import secrets

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import text

from app.extensions import db
from app.forms import BusPassApplicationForm, TicketBookingForm
from app.models import BusPass, BusPassApplication, BusTicket, Route, User, VerificationLog
from app.services import (
    build_qr_payload,
    generate_qr_data_uri,
    generate_unique_ticket_id,
    generate_verification_token,
    render_digital_pass_png,
    render_ticket_png,
    save_uploaded_document,
    sync_expired_passes,
)

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def landing():
    """Render the SaaS landing page with live platform statistics."""
    sync_expired_passes()
    stats = {
        "total_users": User.query.filter_by(role="student").count(),
        "active_passes": BusPass.query.filter_by(status="active").count(),
        "total_routes": Route.query.filter_by(is_active=True).count(),
        "total_verifications": VerificationLog.query.count(),
    }
    routes = Route.query.filter_by(is_active=True).order_by(Route.route_code.asc()).all()
    return render_template("landing.html", stats=stats, routes=routes)


@main_bp.route("/health")
def health():
    """Cloud health-check endpoint verifying Flask and database connectivity."""
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": "connected"}), 200
    except Exception as exc:
        current_app.logger.exception("Health check database error: %s", exc)
        return jsonify({"status": "error", "database": "unavailable"}), 500


@main_bp.route("/dashboard")
@login_required
def dashboard():
    """Render the student/passenger dashboard with live stats and active pass status."""
    if current_user.is_admin:
        return redirect(url_for("admin.dashboard"))

    sync_expired_passes(current_user.id)

    applications = (
        BusPassApplication.query.filter_by(user_id=current_user.id)
        .order_by(BusPassApplication.created_at.desc())
        .all()
    )
    tickets = (
        BusTicket.query.filter_by(user_id=current_user.id)
        .order_by(BusTicket.booked_at.desc())
        .limit(10)
        .all()
    )

    latest_pass = (
        BusPass.query.filter_by(user_id=current_user.id)
        .order_by(BusPass.issued_at.desc())
        .first()
    )
    active_pass = (
        BusPass.query.filter_by(user_id=current_user.id, status="active")
        .order_by(BusPass.issued_at.desc())
        .first()
    )

    stats = {
        "total_applications": len(applications),
        "approved": sum(1 for a in applications if a.status == "approved"),
        "pending": sum(1 for a in applications if a.status == "pending"),
        "rejected": sum(1 for a in applications if a.status == "rejected"),
        "total_tickets": BusTicket.query.filter_by(user_id=current_user.id).count(),
    }

    return render_template(
        "user/dashboard.html",
        applications=applications,
        tickets=tickets,
        latest_pass=latest_pass,
        active_pass=active_pass,
        stats=stats,
    )


@main_bp.route("/apply", methods=["GET", "POST"])
@login_required
def apply_pass():
    """Submit a new bus pass application with route selection and document upload."""
    if current_user.is_admin:
        flash("Administrators manage passes from the Admin Dashboard.", "info")
        return redirect(url_for("admin.dashboard"))

    active_routes = Route.query.filter_by(is_active=True).order_by(Route.route_code.asc()).all()
    if not active_routes:
        flash("No transit routes are currently available. Please contact the administrator.", "warning")
        return redirect(url_for("main.dashboard"))

    form = BusPassApplicationForm()
    form.route_id.choices = [
        (r.id, f"{r.route_code} — {r.route_name} (₹{r.monthly_fare:.0f}/mo)")
        for r in active_routes
    ]

    if request.method == "GET":
        form.applicant_name.data = current_user.full_name
        form.phone.data = current_user.phone

    if form.validate_on_submit():
        selected_route = Route.query.filter_by(id=form.route_id.data, is_active=True).first()
        if not selected_route:
            flash("Selected bus route is invalid or inactive.", "error")
            return render_template("user/apply.html", form=form, routes=active_routes), 400

        existing_pending = BusPassApplication.query.filter_by(
            user_id=current_user.id,
            route_id=selected_route.id,
            status="pending",
        ).first()
        if existing_pending:
            flash(
                "You already have a pending application for this route. Please wait for admin review.",
                "warning",
            )
            return redirect(url_for("main.dashboard"))

        try:
            stored_name, original_name = save_uploaded_document(
                form.document.data,
                current_app.config["UPLOAD_FOLDER"],
                current_app.config["ALLOWED_EXTENSIONS"],
            )
        except ValueError as err:
            flash(str(err), "error")
            return render_template("user/apply.html", form=form, routes=active_routes), 400

        calculated_fare = selected_route.calculate_fare(form.duration_months.data)
        application = BusPassApplication(
            user_id=current_user.id,
            route_id=selected_route.id,
            applicant_name=form.applicant_name.data.strip(),
            phone=form.phone.data.strip(),
            address=form.address.data.strip(),
            emergency_contact=form.emergency_contact.data.strip(),
            duration_months=form.duration_months.data,
            calculated_fare=calculated_fare,
            document_filename=stored_name,
            document_original_name=original_name,
            status="pending",
        )
        db.session.add(application)
        db.session.commit()

        flash("Bus pass application submitted successfully! It is now pending admin verification.", "success")
        return redirect(url_for("main.dashboard"))

    return render_template("user/apply.html", form=form, routes=active_routes)


@main_bp.route("/pass")
@main_bp.route("/pass/<string:pass_id>")
@login_required
def digital_pass(pass_id: str | None = None):
    """Display the user's digital bus pass with QR code and validity details."""
    sync_expired_passes()

    if pass_id:
        bus_pass = BusPass.query.filter_by(pass_id=pass_id.strip().upper()).first_or_404()
        if bus_pass.user_id != current_user.id and not current_user.is_admin:
            abort(403)
    else:
        bus_pass = (
            BusPass.query.filter_by(user_id=current_user.id)
            .order_by(BusPass.issued_at.desc())
            .first()
        )

    qr_data_uri = generate_qr_data_uri(bus_pass.qr_code_data) if bus_pass else None
    all_passes = (
        BusPass.query.filter_by(user_id=current_user.id)
        .order_by(BusPass.issued_at.desc())
        .all()
    )
    return render_template(
        "user/digital_pass.html",
        bus_pass=bus_pass,
        qr_data_uri=qr_data_uri,
        all_passes=all_passes,
    )


@main_bp.route("/pass/<string:pass_id>/download")
@login_required
def download_pass(pass_id: str):
    """Download a high-resolution PNG card of the digital bus pass."""
    bus_pass = BusPass.query.filter_by(pass_id=pass_id.strip().upper()).first_or_404()
    if bus_pass.user_id != current_user.id and not current_user.is_admin:
        abort(403)

    sync_expired_passes(bus_pass.user_id)
    png_buffer = render_digital_pass_png(bus_pass)
    return send_file(
        png_buffer,
        mimetype="image/png",
        as_attachment=True,
        download_name=f"{bus_pass.pass_id}.png",
    )


@main_bp.route("/uploads/<path:filename>")
@login_required
def view_uploaded_document(filename: str):
    """Serve uploaded identity documents strictly to the owner or an administrator."""
    application = BusPassApplication.query.filter_by(document_filename=filename).first_or_404()
    if application.user_id != current_user.id and not current_user.is_admin:
        abort(403)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], application.document_filename)


@main_bp.route("/book-ticket", methods=["GET", "POST"])
@login_required
def book_ticket():
    """Book an instant online bus ticket with authoritative server-side fare calculation."""
    if current_user.is_admin:
        flash("Administrators manage tickets and passes from the Admin Dashboard.", "info")
        return redirect(url_for("admin.dashboard"))

    active_routes = Route.query.filter_by(is_active=True).order_by(Route.route_code.asc()).all()
    if not active_routes:
        flash("No transit routes are currently active.", "warning")
        return redirect(url_for("main.dashboard"))

    form = TicketBookingForm()
    form.route_id.choices = [
        (r.id, f"{r.route_code} — {r.route_name} (Single: ₹{(r.monthly_fare / 25):.2f})")
        for r in active_routes
    ]

    if form.validate_on_submit():
        selected_route = Route.query.filter_by(id=form.route_id.data, is_active=True).first()
        if not selected_route:
            flash("Selected bus route is invalid or inactive.", "error")
            return render_template("user/book_ticket.html", form=form, routes=active_routes), 400

        # Server-side authoritative pricing prevents client-side fare tampering
        unit_fare, total_fare = selected_route.calculate_ticket_fare(
            form.trip_type.data,
            form.passenger_count.data,
        )
        ticket_id = generate_unique_ticket_id()
        token = generate_verification_token()

        configured_base = current_app.config.get("APP_BASE_URL", "")
        if configured_base and "127.0.0.1" not in configured_base and "localhost" not in configured_base:
            base_url = configured_base
        else:
            base_url = request.url_root.rstrip("/")

        qr_payload = build_qr_payload(ticket_id, token, base_url)

        ticket = BusTicket(
            ticket_id=ticket_id,
            user_id=current_user.id,
            route_id=selected_route.id,
            travel_date=form.travel_date.data,
            trip_type=form.trip_type.data,
            passenger_count=form.passenger_count.data,
            unit_fare=unit_fare,
            total_fare=total_fare,
            verification_token=token,
            status="active",
            qr_code_data=qr_payload,
        )
        db.session.add(ticket)
        db.session.commit()

        flash(f"Ticket {ticket_id} booked successfully! Total fare: ₹{total_fare:.2f}.", "success")
        return redirect(url_for("main.ticket_detail", ticket_id=ticket_id))

    return render_template("user/book_ticket.html", form=form, routes=active_routes)


@main_bp.route("/tickets/<string:ticket_id>")
@login_required
def ticket_detail(ticket_id: str):
    """Display an issued online e-ticket strictly to its owner or an administrator."""
    sync_expired_passes()
    ticket = BusTicket.query.filter_by(ticket_id=ticket_id.strip().upper()).first_or_404()
    if ticket.user_id != current_user.id and not current_user.is_admin:
        abort(403)

    qr_data_uri = generate_qr_data_uri(ticket.qr_code_data)
    return render_template("user/ticket_detail.html", ticket=ticket, qr_data_uri=qr_data_uri)


@main_bp.route("/tickets/<string:ticket_id>/download")
@login_required
def download_ticket(ticket_id: str):
    """Download a PNG copy of an e-ticket strictly for owner or admin."""
    ticket = BusTicket.query.filter_by(ticket_id=ticket_id.strip().upper()).first_or_404()
    if ticket.user_id != current_user.id and not current_user.is_admin:
        abort(403)

    sync_expired_passes(ticket.user_id)
    png_buffer = render_ticket_png(ticket)
    return send_file(
        png_buffer,
        mimetype="image/png",
        as_attachment=True,
        download_name=f"{ticket.ticket_id}.png",
    )


def _perform_verification(pass_id: str, token: str | None = None) -> dict:
    """Verify either a BusPass (BP-...) or BusTicket (TK-...) against DB state and QR token."""
    clean_id = pass_id.strip().upper()
    bus_pass = BusPass.query.filter_by(pass_id=clean_id).first()
    ticket = None if bus_pass else BusTicket.query.filter_by(ticket_id=clean_id).first()
    record = bus_pass or ticket

    if not record:
        log = VerificationLog(
            pass_id=clean_id,
            verified_by=current_user.id if current_user.is_authenticated else None,
            verification_result="invalid",
            notes="Pass/Ticket ID not found in registry.",
        )
        db.session.add(log)
        db.session.commit()
        return {
            "found": False,
            "kind": None,
            "result": "invalid",
            "token_verified": False,
            "message": f"No digital pass or ticket found matching ID '{clean_id}'.",
            "bus_pass": None,
            "ticket": None,
        }

    record.sync_expiry()
    db.session.commit()

    token_verified = False
    if token:
        token_verified = secrets.compare_digest(record.verification_token, token.strip())
        if not token_verified:
            log = VerificationLog(
                pass_id=clean_id,
                bus_pass_id=bus_pass.id if bus_pass else None,
                verified_by=current_user.id if current_user.is_authenticated else None,
                verification_result="invalid",
                notes="QR security token mismatch.",
            )
            db.session.add(log)
            db.session.commit()
            return {
                "found": False,
                "kind": None,
                "result": "invalid",
                "token_verified": False,
                "message": "QR verification token is invalid or tampered.",
                "bus_pass": None,
                "ticket": None,
            }

    if record.status == "active":
        result = "valid"
        message = (
            "Pass is authentic and currently valid for travel."
            if bus_pass
            else "Ticket is authentic and valid for travel on the booked date."
        )
    elif record.status == "expired":
        result = "expired"
        exp_date = bus_pass.valid_until if bus_pass else ticket.travel_date
        message = f"{'Pass' if bus_pass else 'Ticket'} expired on {exp_date.strftime('%d %b %Y')}."
    else:
        result = "revoked"
        message = f"This {'bus pass' if bus_pass else 'ticket'} has been revoked/cancelled."

    log = VerificationLog(
        pass_id=clean_id,
        bus_pass_id=bus_pass.id if bus_pass else None,
        verified_by=current_user.id if current_user.is_authenticated else None,
        verification_result=result,
        notes="QR token verified." if token_verified else "Manual ID lookup.",
    )
    db.session.add(log)
    db.session.commit()

    return {
        "found": True,
        "kind": "pass" if bus_pass else "ticket",
        "result": result,
        "token_verified": token_verified,
        "message": message,
        "bus_pass": bus_pass,
        "ticket": ticket,
    }


@main_bp.route("/verify", methods=["GET"])
def verify_pass():
    """Verify digital bus pass authenticity via Pass ID or scanned QR link."""
    pass_id = request.args.get("pass_id", "").strip()
    token = request.args.get("token", "").strip() or None
    verification = _perform_verification(pass_id, token) if pass_id else None
    return render_template(
        "verify.html",
        pass_id=pass_id,
        verification=verification,
    )


@main_bp.route("/api/verify", methods=["GET"])
def api_verify_pass():
    """JSON verification endpoint for scanners and automated checks."""
    pass_id = request.args.get("pass_id", "").strip()
    token = request.args.get("token", "").strip() or None
    if not pass_id:
        return jsonify({"error": "pass_id query parameter is required."}), 400

    res = _perform_verification(pass_id, token)
    bp = res["bus_pass"]
    tk = res.get("ticket")
    payload = {
        "pass_id": pass_id.upper(),
        "kind": res.get("kind"),
        "result": res["result"],
        "token_verified": res["token_verified"],
        "message": res["message"],
    }
    if bp:
        payload["pass"] = {
            "holder": bp.user.full_name,
            "student_id": bp.user.student_id,
            "route": f"{bp.route.route_code} - {bp.route.route_name}",
            "valid_from": bp.valid_from.isoformat(),
            "valid_until": bp.valid_until.isoformat(),
            "status": bp.status,
        }
    elif tk:
        payload["ticket"] = {
            "holder": tk.user.full_name,
            "student_id": tk.user.student_id,
            "route": f"{tk.route.route_code} - {tk.route.route_name}",
            "travel_date": tk.travel_date.isoformat(),
            "trip_type": tk.trip_type,
            "passenger_count": tk.passenger_count,
            "total_fare": str(tk.total_fare),
            "status": tk.status,
        }
    status_code = 200 if res["result"] == "valid" else 404 if not res["found"] else 200
    return jsonify(payload), status_code
