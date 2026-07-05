"""
REST API blueprint (v1).
JSON endpoints consumed by the dashboard charts and external integrations.
All routes require authentication (session cookie).
"""
from flask import Blueprint, jsonify, current_app
from flask_login import login_required, current_user

from parking_system.database import get_db

api_bp = Blueprint("api", __name__)


@api_bp.route("/stats")
@login_required
def stats():
    """Overall KPI summary for the current user."""
    db  = get_db()
    uid = current_user.id

    total_slots = db.execute(
        "SELECT COUNT(*) FROM parking_slots WHERE user_id = ?",
        (uid,),
    ).fetchone()[0]
    occupied_slots = db.execute(
        "SELECT COUNT(*) FROM parking_slots WHERE user_id = ? AND is_occupied = 1",
        (uid,),
    ).fetchone()[0]
    total_revenue = db.execute(
        "SELECT COALESCE(SUM(total_fee), 0) FROM parking_records WHERE user_id = ?",
        (uid,),
    ).fetchone()[0]
    total_sessions = db.execute(
        "SELECT COUNT(*) FROM parking_records WHERE user_id = ?", (uid,)
    ).fetchone()[0]

    return jsonify({
        "total_slots":    total_slots,
        "occupied_slots": occupied_slots,
        "free_slots":     total_slots - occupied_slots,
        "occupancy_pct":  round(occupied_slots / total_slots * 100, 1) if total_slots else 0,
        "total_revenue":  round(total_revenue, 2),
        "total_sessions": total_sessions,
    })


@api_bp.route("/revenue/trend")
@login_required
def revenue_trend():
    """Daily revenue for the last 7 days."""
    db = get_db()
    rows = db.execute("""
        SELECT DATE(exit_time) AS day, ROUND(SUM(total_fee), 2) AS revenue
        FROM parking_records
        WHERE exit_time IS NOT NULL AND user_id = ?
          AND exit_time >= DATE('now', '-6 days')
        GROUP BY day
        ORDER BY day ASC
    """, (current_user.id,)).fetchall()

    return jsonify([{"day": r["day"], "revenue": r["revenue"]} for r in rows])


@api_bp.route("/slots")
@login_required
def slots():
    """Current state of all parking slots."""
    db   = get_db()
    rows = db.execute(
        "SELECT * FROM parking_slots WHERE user_id = ? ORDER BY slot_type, slot_label",
        (current_user.id,),
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@api_bp.route("/parked")
@login_required
def parked():
    """All vehicles currently parked (for the logged-in user)."""
    db  = get_db()
    uid = current_user.id
    rows = db.execute("""
        SELECT pr.record_id, pr.entry_time,
               v.plate_number, v.vehicle_type,
               ps.slot_label
        FROM parking_records pr
        JOIN vehicles v  ON pr.vehicle_id = v.vehicle_id
        JOIN parking_slots ps ON pr.slot_id = ps.slot_id
        WHERE pr.exit_time IS NULL AND pr.user_id = ?
    """, (uid,)).fetchall()

    return jsonify([dict(r) for r in rows])