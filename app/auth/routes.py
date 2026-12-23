"""Authentication routes: register, login, and secure logout."""

from __future__ import annotations

from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db
from app.forms import LoginForm, RegisterForm
from app.models import User

auth_bp = Blueprint("auth", __name__)


def _is_safe_redirect(target: str | None) -> bool:
    """Prevent open-redirect vulnerabilities by ensuring target stays on same host."""
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.netloc and not parsed.scheme and target.startswith("/")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new student/passenger account."""
    if current_user.is_authenticated:
        return redirect(url_for("admin.dashboard" if current_user.is_admin else "main.dashboard"))

    form = RegisterForm()
    if form.validate_on_submit():
        user = User(
            full_name=form.full_name.data.strip(),
            email=form.email.data.strip().lower(),
            phone=form.phone.data.strip(),
            student_id=form.student_id.data.strip().upper(),
            institution=form.institution.data.strip(),
            department=form.department.data.strip(),
            role="student",
            is_active_account=True,
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()

        flash("Account created successfully! Sign in to apply for your digital bus pass.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing user or administrator."""
    if current_user.is_authenticated:
        return redirect(url_for("admin.dashboard" if current_user.is_admin else "main.dashboard"))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()

        if user is None or not user.check_password(form.password.data):
            flash("Invalid email address or password. Please try again.", "error")
            return render_template("auth/login.html", form=form), 401

        if not user.is_active:
            flash("Your account has been suspended. Please contact the administrator.", "error")
            return render_template("auth/login.html", form=form), 403

        login_user(user, remember=form.remember_me.data)
        flash(f"Welcome back, {user.full_name}!", "success")

        next_page = request.args.get("next")
        if _is_safe_redirect(next_page):
            return redirect(next_page)

        return redirect(url_for("admin.dashboard" if user.is_admin else "main.dashboard"))

    return render_template("auth/login.html", form=form)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """Terminate the authenticated user session securely."""
    logout_user()
    flash("You have been signed out securely.", "info")
    return redirect(url_for("main.landing"))
