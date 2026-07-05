"""
Auth blueprint — signup, login, logout, delete account.
Passwords are hashed with Werkzeug's PBKDF2-SHA256 (never MD5).
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

from parking_system.database import get_db, ensure_user_slots
from ..models import User

auth_bp = Blueprint("auth", __name__)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _validate_signup(form):
    """Return list of error messages for the signup form."""
    errors = []
    required = ["first_name", "last_name", "email", "username", "password"]
    for field in required:
        if not form.get(field, "").strip():
            errors.append(f"{field.replace('_',' ').title()} is required.")
    if len(form.get("password", "")) < 8:
        errors.append("Password must be at least 8 characters.")
    if "@" not in form.get("email", ""):
        errors.append("Enter a valid email address.")
    return errors


# ── Routes ────────────────────────────────────────────────────────────────────

@auth_bp.route("/signup", methods=["GET", "POST"])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for("parking.dashboard"))

    if request.method == "POST":
        form = request.form
        errors = _validate_signup(form)
        if errors:
            for e in errors:
                flash(e, "error")
            return redirect(url_for("auth.signup"))

        first_name  = form["first_name"].strip()
        last_name   = form["last_name"].strip()
        email       = form["email"].strip().lower()
        username    = form["username"].strip().lower()
        password    = form["password"]

        db = get_db()
        exists = db.execute(
            "SELECT 1 FROM users WHERE username = ? OR email = ?",
            (username, email),
        ).fetchone()

        if exists:
            flash("Username or email is already taken.", "error")
            return redirect(url_for("auth.signup"))

        hashed = generate_password_hash(password)
        cursor = db.execute(
            "INSERT INTO users (username, password, first_name, last_name, email) VALUES (?,?,?,?,?)",
            (username, hashed, first_name, last_name, email),
        )
        user_id = cursor.lastrowid
        ensure_user_slots(db, user_id)
        db.commit()
        flash("Account created! Please log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/signup.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("parking.dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")

        db = get_db()
        row = db.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()

        if row and check_password_hash(row["password"], password):
            user = User._from_row(row)
            login_user(user, remember=request.form.get("remember") == "on")
            flash(f"Welcome back, {user.first_name}!", "success")
            next_page = request.args.get("next")
            return redirect(next_page or url_for("parking.dashboard"))

        flash("Invalid username or password.", "error")
        return redirect(url_for("auth.login"))

    return render_template("auth/login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/delete_account", methods=["POST"])
@login_required
def delete_account():
    db = get_db()
    # CASCADE on users table handles vehicles + records
    db.execute("DELETE FROM users WHERE user_id = ?", (current_user.id,))
    db.commit()
    logout_user()
    flash("Your account and all data have been permanently deleted.", "info")
    return redirect(url_for("auth.signup"))