"""Administrator dashboard: application approvals, user control, routes, and verification."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import or_

from app.decorators import admin_required
from app.extensions import db
from app.forms import RouteForm
from app.models import BusPass, BusPassApplication, Route, User, VerificationLog
from app.services import (
    build_qr_payload,
    compute_validity_dates,
    generate_unique_pass_id,
    generate_verification_token,
    sync_expired_passes,
)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/")
@admin_required
def dashboard():
    """Render the Admin Dashboard with analytics, applications, users, and routes."""
    sync_expired_passes()

    status_filter = request.args.get("status", "all").strip().lower()
    search_query = request.args.get("q", "").strip()

    stats = {
        "total_users": User.query.filter_by(role="student").count(),
        "pending_applications": BusPassApplication.query.filter_by(status="pending").count(),
        "approved_applications": BusPassApplication.query.filter_by(status="approved").count(),
        "rejected_applications": BusPassApplication.query.filter_by(status="rejected").count(),
        "active_passes": BusPass.query.filter_by(status="active").count(),
        "total_verifications": VerificationLog.query.count(),
    }

    apps_query = BusPassApplication.query.join(User, BusPassApplication.user_id == User.id).join(
        Route, BusPassApplication.route_id == Route.id
    )
    if status_filter in {"pending", "approved", "rejected"}:
        apps_query = apps_query.filter(BusPassApplication.status == status_filter)
    if search_query:
        like_pattern = f"%{search_query}%"
        apps_query = apps_query.filter(
            or_(
                BusPassApplication.applicant_name.ilike(like_pattern),
                User.email.ilike(like_pattern),
                User.student_id.ilike(like_pattern),
                Route.route_code.ilike(like_pattern),
            )
        )

    applications = apps_query.order_by(BusPassApplication.created_at.desc()).all()
    users = User.query.order_by(User.created_at.desc()).all()
    routes = Route.query.order_by(Route.route_code.asc()).all()
    recent_verifications = VerificationLog.query.order_by(VerificationLog.verified_at.desc()).limit(10).all()
    route_form = RouteForm()

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        applications=applications,
        users=users,
        routes=routes,
        recent_verifications=recent_verifications,
        route_form=route_form,
        status_filter=status_filter,
        search_query=search_query,
    )


@admin_bp.route("/applications/<int:application_id>/approve", methods=["POST"])
@admin_required
def approve_application(application_id: int):
    """Approve a pending application and issue a verifiable digital bus pass."""
    application = db.get_or_404(BusPassApplication, application_id)
    if application.status != "pending":
        flash("Only pending applications can be approved.", "warning")
        return redirect(url_for("admin.dashboard"))

    remarks = request.form.get("remarks", "").strip()[:500]
    pass_id = generate_unique_pass_id()
    token = generate_verification_token()
    valid_from, valid_until = compute_validity_dates(application.duration_months)

    configured_base = current_app.config.get("APP_BASE_URL", "")
    if configured_base and "127.0.0.1" not in configured_base and "localhost" not in configured_base:
        base_url = configured_base
    else:
        base_url = request.url_root.rstrip("/")

    qr_payload = build_qr_payload(pass_id, token, base_url)

    bus_pass = BusPass(
        pass_id=pass_id,
        user_id=application.user_id,
        application_id=application.id,
        route_id=application.route_id,
        verification_token=token,
        valid_from=valid_from,
        valid_until=valid_until,
        status="active",
        qr_code_data=qr_payload,
    )

    application.status = "approved"
    application.admin_remarks = remarks or "Approved and digital pass issued."
    application.reviewed_by = current_user.id
    application.reviewed_at = datetime.now(timezone.utc)

    db.session.add(bus_pass)
    db.session.commit()

    flash(f"Application #{application.id} approved! Issued pass {pass_id}.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/applications/<int:application_id>/reject", methods=["POST"])
@admin_required
def reject_application(application_id: int):
    """Reject a pending application with optional admin remarks."""
    application = db.get_or_404(BusPassApplication, application_id)
    if application.status != "pending":
        flash("Only pending applications can be rejected.", "warning")
        return redirect(url_for("admin.dashboard"))

    remarks = request.form.get("remarks", "").strip()[:500]
    application.status = "rejected"
    application.admin_remarks = remarks or "Application did not meet verification requirements."
    application.reviewed_by = current_user.id
    application.reviewed_at = datetime.now(timezone.utc)
    db.session.commit()

    flash(f"Application #{application.id} has been rejected.", "info")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/passes/<string:pass_id>/revoke", methods=["POST"])
@admin_required
def revoke_pass(pass_id: str):
    """Revoke an active digital bus pass."""
    bus_pass = BusPass.query.filter_by(pass_id=pass_id.strip().upper()).first_or_404()
    bus_pass.status = "revoked"
    db.session.commit()
    flash(f"Pass {bus_pass.pass_id} has been revoked.", "warning")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/toggle-status", methods=["POST"])
@admin_required
def toggle_user_status(user_id: int):
    """Activate or suspend a user account."""
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash("You cannot suspend your own administrator account.", "error")
        return redirect(url_for("admin.dashboard"))

    user.is_active_account = not user.is_active_account
    db.session.commit()
    state = "activated" if user.is_active_account else "suspended"
    flash(f"Account for {user.full_name} has been {state}.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/routes", methods=["POST"])
@admin_required
def create_route():
    """Create a new bus route from the Admin Dashboard."""
    form = RouteForm()
    if form.validate_on_submit():
        code = form.route_code.data.strip().upper()
        if Route.query.filter_by(route_code=code).first():
            flash(f"Route code '{code}' already exists.", "error")
            return redirect(url_for("admin.dashboard"))

        route = Route(
            route_code=code,
            route_name=form.route_name.data.strip(),
            origin=form.origin.data.strip(),
            destination=form.destination.data.strip(),
            distance_km=form.distance_km.data,
            monthly_fare=form.monthly_fare.data,
            is_active=True,
        )
        db.session.add(route)
        db.session.commit()
        flash(f"Route {code} added successfully.", "success")
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                flash(err, "error")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/routes/<int:route_id>/toggle", methods=["POST"])
@admin_required
def toggle_route(route_id: int):
    """Toggle a route between active and inactive."""
    route = db.get_or_404(Route, route_id)
    route.is_active = not route.is_active
    db.session.commit()
    status_label = "enabled" if route.is_active else "disabled"
    flash(f"Route {route.route_code} {status_label}.", "info")
    return redirect(url_for("admin.dashboard"))
