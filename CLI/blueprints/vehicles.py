"""
Vehicles blueprint.
Handles registration and listing of vehicles scoped to the logged-in user.
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user

from parking_system.database import get_db

vehicles_bp = Blueprint("vehicles", __name__)

VALID_TYPES = {"Car", "Bike", "Truck"}


def _validate_plate(plate: str) -> bool:
    """Basic plate sanity check — alphanumeric, 2–15 chars."""
    cleaned = plate.replace("-", "").replace(" ", "")
    return 2 <= len(cleaned) <= 15 and cleaned.isalnum()


@vehicles_bp.route("/vehicles")
@login_required
def list_vehicles():
    search = request.args.get("q", "").strip()
    db = get_db()

    query = """
        SELECT * FROM vehicles
        WHERE user_id = ?
    """
    params = [current_user.id]

    if search:
        query += " AND (plate_number LIKE ? OR owner_name LIKE ?)"
        like = f"%{search}%"
        params += [like, like]

    query += " ORDER BY created_at DESC"
    vehicles = db.execute(query, params).fetchall()
    return render_template("vehicles/list.html", vehicles=vehicles, search=search)


@vehicles_bp.route("/vehicles/add", methods=["GET", "POST"])
@login_required
def add_vehicle():
    if request.method == "POST":
        plate   = request.form.get("plate_number", "").strip().upper()
        vtype   = request.form.get("vehicle_type", "").strip()
        owner   = request.form.get("owner_name", "").strip()
        phone   = request.form.get("phone_number", "").strip()

        # Server-side validation
        errors = []
        if not plate or not _validate_plate(plate):
            errors.append("Enter a valid plate number (2–15 alphanumeric characters).")
        if vtype not in VALID_TYPES:
            errors.append("Select a valid vehicle type.")
        if not owner:
            errors.append("Owner name is required.")
        if not phone.isdigit() or len(phone) != 10:
            errors.append("Phone number must be exactly 10 digits.")

        if errors:
            for e in errors:
                flash(e, "error")
            return redirect(url_for("vehicles.add_vehicle"))

        db = get_db()
        try:
            db.execute(
                """INSERT INTO vehicles (plate_number, vehicle_type, owner_name, phone_number, user_id)
                   VALUES (?, ?, ?, ?, ?)""",
                (plate, vtype, owner, phone, current_user.id),
            )
            db.commit()
            flash(f"Vehicle {plate} registered successfully.", "success")
            return redirect(url_for("vehicles.list_vehicles"))
        except Exception:
            flash("A vehicle with that plate number is already registered.", "error")
            return redirect(url_for("vehicles.add_vehicle"))

    return render_template("vehicles/add.html")


@vehicles_bp.route("/vehicles/delete/<int:vehicle_id>", methods=["POST"])
@login_required
def delete_vehicle(vehicle_id):
    db = get_db()
    # Ensure vehicle belongs to current user
    row = db.execute(
        "SELECT 1 FROM vehicles WHERE vehicle_id = ? AND user_id = ?",
        (vehicle_id, current_user.id),
    ).fetchone()

    if not row:
        flash("Vehicle not found.", "error")
        return redirect(url_for("vehicles.list_vehicles"))

    # Cannot delete if currently parked
    parked = db.execute(
        "SELECT 1 FROM parking_records WHERE vehicle_id = ? AND exit_time IS NULL",
        (vehicle_id,),
    ).fetchone()

    if parked:
        flash("Cannot delete a vehicle that is currently parked.", "error")
        return redirect(url_for("vehicles.list_vehicles"))

    db.execute("DELETE FROM vehicles WHERE vehicle_id = ?", (vehicle_id,))
    db.commit()
    flash("Vehicle removed.", "success")
    return redirect(url_for("vehicles.list_vehicles"))