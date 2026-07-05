"""
Parking blueprint.
Dashboard, park/exit operations, and revenue report.
"""
from datetime import datetime

from flask import (
    Blueprint, render_template, request,
    redirect, url_for, flash, current_app,
    make_response,
)
from flask_login import login_required, current_user

from parking_system.database import get_db, sync_slot_occupancy

parking_bp = Blueprint("parking", __name__)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _calc_fee(vehicle_type: str, entry_time, exit_time=None) -> float:
    rates = current_app.config["RATES"]
    min_hours = current_app.config["MIN_HOURS"]
    exit_dt = exit_time or datetime.utcnow()

    if isinstance(entry_time, str):
        entry_time = datetime.fromisoformat(entry_time)
    if isinstance(exit_dt, str):
        exit_dt = datetime.fromisoformat(exit_dt)

    hours = max((exit_dt - entry_time).total_seconds() / 3600, min_hours)
    return round(hours * rates.get(vehicle_type, 20), 2)


# ── Dashboard ─────────────────────────────────────────────────────────────────

@parking_bp.route("/")
@login_required
def dashboard():
    db = get_db()
    uid = current_user.id
    sync_slot_occupancy(db, uid)

    # Currently parked (user's vehicles only)
    parked = db.execute("""
        SELECT pr.record_id, pr.entry_time,
               v.plate_number, v.vehicle_type,
               ps.slot_label, ps.slot_id
        FROM parking_records pr
        JOIN vehicles v  ON pr.vehicle_id = v.vehicle_id
        JOIN parking_slots ps ON pr.slot_id = ps.slot_id
        WHERE pr.exit_time IS NULL AND pr.user_id = ?
        ORDER BY pr.entry_time DESC
    """, (uid,)).fetchall()

    # KPI stats
    total_slots = db.execute(
        "SELECT COUNT(*) FROM parking_slots WHERE user_id = ?",
        (uid,),
    ).fetchone()[0]
    occupied_slots = db.execute(
        "SELECT COUNT(*) FROM parking_records WHERE user_id = ? AND exit_time IS NULL",
        (uid,),
    ).fetchone()[0]
    free_slots = total_slots - occupied_slots

    total_revenue = db.execute(
        "SELECT COALESCE(SUM(total_fee), 0) FROM parking_records WHERE user_id = ?",
        (uid,),
    ).fetchone()[0]

    total_exits = db.execute(
        "SELECT COUNT(*) FROM parking_records WHERE exit_time IS NOT NULL AND user_id = ?",
        (uid,),
    ).fetchone()[0]

    # Revenue last 7 days (for chart)
    revenue_trend = db.execute("""
        SELECT DATE(exit_time) AS day, ROUND(SUM(total_fee), 2) AS revenue
        FROM parking_records
        WHERE exit_time IS NOT NULL AND user_id = ?
          AND exit_time >= DATE('now', '-6 days')
        GROUP BY day
        ORDER BY day ASC
    """, (uid,)).fetchall()
    revenue_trend = [dict(row) for row in revenue_trend]

    # Vehicle-type breakdown
    type_breakdown = db.execute("""
        SELECT v.vehicle_type, COUNT(*) AS cnt
        FROM parking_records pr
        JOIN vehicles v ON pr.vehicle_id = v.vehicle_id
        WHERE pr.user_id = ?
        GROUP BY v.vehicle_type
    """, (uid,)).fetchall()
    type_breakdown = [dict(row) for row in type_breakdown]

    return render_template(
        "parking/dashboard.html",
        parked=parked,
        total_slots=total_slots,
        occupied_slots=occupied_slots,
        free_slots=free_slots,
        total_revenue=round(total_revenue, 2),
        total_exits=total_exits,
        revenue_trend=list(revenue_trend),
        type_breakdown=type_breakdown,
    )


# ── Park a vehicle ────────────────────────────────────────────────────────────

@parking_bp.route("/park", methods=["GET", "POST"])
@login_required
def park_vehicle():
    db = get_db()

    if request.method == "POST":
        vehicle_id = request.form.get("vehicle_id")
        slot_id    = request.form.get("slot_id")

        if not vehicle_id or not slot_id:
            flash("Select both a vehicle and a slot.", "error")
            return redirect(url_for("parking.park_vehicle"))

        # Ownership check
        vehicle = db.execute(
            "SELECT * FROM vehicles WHERE vehicle_id = ? AND user_id = ?",
            (vehicle_id, current_user.id),
        ).fetchone()
        if not vehicle:
            flash("Vehicle not found.", "error")
            return redirect(url_for("parking.park_vehicle"))

        # Slot type must match vehicle type
        slot = db.execute(
            "SELECT * FROM parking_slots WHERE slot_id = ? AND user_id = ?",
            (slot_id, current_user.id),
        ).fetchone()
        if not slot:
            flash("Slot is unavailable.", "error")
            return redirect(url_for("parking.park_vehicle"))

        active_slot = db.execute(
            "SELECT 1 FROM parking_records WHERE slot_id = ? AND user_id = ? AND exit_time IS NULL",
            (slot_id, current_user.id),
        ).fetchone()
        if active_slot:
            flash("Slot is unavailable.", "error")
            return redirect(url_for("parking.park_vehicle"))

        if slot["slot_type"] != vehicle["vehicle_type"]:
            flash(
                f"Slot {slot['slot_label']} is for {slot['slot_type']}s only. "
                f"Your vehicle is a {vehicle['vehicle_type']}.",
                "error",
            )
            return redirect(url_for("parking.park_vehicle"))

        # Check vehicle not already parked
        already = db.execute(
            "SELECT 1 FROM parking_records WHERE vehicle_id = ? AND exit_time IS NULL",
            (vehicle_id,),
        ).fetchone()
        if already:
            flash("This vehicle is already parked.", "error")
            return redirect(url_for("parking.park_vehicle"))

        db.execute(
            "INSERT INTO parking_records (vehicle_id, slot_id, user_id) VALUES (?, ?, ?)",
            (vehicle_id, slot_id, current_user.id),
        )
        sync_slot_occupancy(db, current_user.id)
        db.commit()
        flash(f"Vehicle parked in slot {slot['slot_label']}.", "success")
        return redirect(url_for("parking.dashboard"))

    # GET — build vehicle + slot selects
    vehicles = db.execute(
        """SELECT v.* FROM vehicles v
           WHERE v.user_id = ?
           AND NOT EXISTS (
               SELECT 1 FROM parking_records pr
               WHERE pr.vehicle_id = v.vehicle_id AND pr.exit_time IS NULL
           )
           ORDER BY v.plate_number""",
        (current_user.id,),
    ).fetchall()

    slots = db.execute(
        """
        SELECT ps.*
        FROM parking_slots ps
        WHERE ps.user_id = ?
          AND NOT EXISTS (
            SELECT 1
            FROM parking_records pr
            WHERE pr.slot_id = ps.slot_id AND pr.user_id = ? AND pr.exit_time IS NULL
        )
        ORDER BY ps.slot_type, ps.slot_label
        """,
        (current_user.id, current_user.id),
    ).fetchall()

    return render_template("parking/park.html", vehicles=vehicles, slots=slots)


# ── Exit a vehicle ────────────────────────────────────────────────────────────

@parking_bp.route("/exit/<int:record_id>")
@login_required
def exit_vehicle(record_id):
    db = get_db()
    record = db.execute("""
        SELECT pr.*, v.vehicle_type, v.plate_number, ps.slot_id, ps.slot_label
        FROM parking_records pr
        JOIN vehicles v  ON pr.vehicle_id = v.vehicle_id
        JOIN parking_slots ps ON pr.slot_id = ps.slot_id
        WHERE pr.record_id = ? AND pr.user_id = ? AND pr.exit_time IS NULL
    """, (record_id, current_user.id)).fetchone()

    if not record:
        flash("Record not found.", "error")
        return redirect(url_for("parking.dashboard"))

    fee = _calc_fee(record["vehicle_type"], record["entry_time"])

    db.execute(
        "UPDATE parking_records SET exit_time = CURRENT_TIMESTAMP, total_fee = ? WHERE record_id = ?",
        (fee, record_id),
    )
    sync_slot_occupancy(db)
    db.commit()
    flash(
        f"Vehicle {record['plate_number']} exited slot {record['slot_label']}. "
        f"Fee charged: ₹{fee}",
        "success",
    )
    return redirect(url_for("parking.dashboard"))


# ── Revenue report ────────────────────────────────────────────────────────────

@parking_bp.route("/revenue")
@login_required
def revenue():
    db     = get_db()
    uid    = current_user.id
    search = request.args.get("q", "").strip()

    query = """
        SELECT pr.record_id, pr.entry_time, pr.exit_time, pr.total_fee,
               v.plate_number, v.vehicle_type,
               ps.slot_label
        FROM parking_records pr
        JOIN vehicles v  ON pr.vehicle_id = v.vehicle_id
        JOIN parking_slots ps ON pr.slot_id = ps.slot_id
        WHERE pr.exit_time IS NOT NULL AND pr.user_id = ?
    """
    params = [uid]
    if search:
        query += " AND (v.plate_number LIKE ? OR v.vehicle_type LIKE ?)"
        like = f"%{search}%"
        params += [like, like]

    query += " ORDER BY pr.exit_time DESC"
    records = db.execute(query, params).fetchall()

    total_revenue = sum(r["total_fee"] for r in records if r["total_fee"])
    return render_template(
        "parking/revenue.html",
        records=records,
        total_revenue=round(total_revenue, 2),
        search=search,
    )
