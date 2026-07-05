"""
Database layer.
Provides a per-request SQLite connection using Flask's g object
and handles schema initialization at startup.
"""
import sqlite3
import click
from flask import g, current_app
from werkzeug.security import generate_password_hash


# ── Connection helpers ────────────────────────────────────────────────────────

def get_db():
    """Return (or open) the per-request database connection."""
    if "db" not in g:
        g.db = sqlite3.connect(
            current_app.config["DATABASE"],
            detect_types=sqlite3.PARSE_DECLTYPES,
        )
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(e=None):
    """Close the request-scoped database connection."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


# ── Schema ───────────────────────────────────────────────────────────────────

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    username   TEXT    UNIQUE NOT NULL,
    password   TEXT    NOT NULL,
    first_name TEXT    NOT NULL,
    last_name  TEXT    NOT NULL,
    email      TEXT    UNIQUE NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS vehicles (
    vehicle_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    plate_number TEXT    NOT NULL,
    vehicle_type TEXT    NOT NULL CHECK (vehicle_type IN ('Car','Bike','Truck')),
    owner_name   TEXT    NOT NULL,
    phone_number TEXT    NOT NULL,
    user_id      INTEGER NOT NULL,
    created_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    UNIQUE (plate_number, user_id)
);

CREATE TABLE IF NOT EXISTS parking_slots (
    slot_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    slot_label TEXT    NOT NULL,
    slot_type  TEXT    NOT NULL CHECK (slot_type IN ('Car','Bike','Truck')),
    user_id    INTEGER,
    is_occupied INTEGER DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS parking_records (
    record_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id INTEGER NOT NULL,
    slot_id    INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    entry_time DATETIME DEFAULT CURRENT_TIMESTAMP,
    exit_time  DATETIME,
    total_fee  REAL,
    FOREIGN KEY (vehicle_id) REFERENCES vehicles(vehicle_id),
    FOREIGN KEY (slot_id)    REFERENCES parking_slots(slot_id),
    FOREIGN KEY (user_id)    REFERENCES users(user_id) ON DELETE CASCADE
);
"""

SEED_SLOTS = [
    ("C-01", "Car"),
    ("C-02", "Car"),
    ("C-03", "Car"),
    ("B-01", "Bike"),
    ("B-02", "Bike"),
    ("T-01", "Truck"),
]


def ensure_slot_user_column(db):
    """Add the user_id column to existing slot tables if needed."""
    columns = [row[1] for row in db.execute("PRAGMA table_info(parking_slots)")]
    if "user_id" not in columns:
        db.execute("ALTER TABLE parking_slots ADD COLUMN user_id INTEGER")

    db.execute("""
        UPDATE parking_slots
        SET user_id = (
            SELECT pr.user_id
            FROM parking_records pr
            WHERE pr.slot_id = parking_slots.slot_id
            ORDER BY pr.record_id DESC
            LIMIT 1
        )
        WHERE user_id IS NULL
    """)


def ensure_user_slots(db, user_id):
    """Create a default set of slots for a user if they do not already have any."""
    exists = db.execute(
        "SELECT 1 FROM parking_slots WHERE user_id = ? LIMIT 1",
        (user_id,),
    ).fetchone()
    if exists:
        return

    db.executemany(
        "INSERT INTO parking_slots (slot_label, slot_type, user_id) VALUES (?, ?, ?)",
        [
            ("C-01", "Car", user_id),
            ("C-02", "Car", user_id),
            ("B-01", "Bike", user_id),
            ("B-02", "Bike", user_id),
            ("T-01", "Truck", user_id),
        ],
    )


def sync_slot_occupancy(db, user_id=None):
    """Reconcile parking slot occupancy flags with active parking records."""
    if user_id is None:
        db.execute("UPDATE parking_slots SET is_occupied = 0")
        db.execute("""
            UPDATE parking_slots
            SET is_occupied = 1
            WHERE slot_id IN (
                SELECT DISTINCT slot_id
                FROM parking_records
                WHERE exit_time IS NULL
            )
        """)
        return

    db.execute("UPDATE parking_slots SET is_occupied = 0 WHERE user_id = ?", (user_id,))
    db.execute("""
        UPDATE parking_slots
        SET is_occupied = 1
        WHERE user_id = ?
          AND slot_id IN (
              SELECT DISTINCT slot_id
              FROM parking_records
              WHERE exit_time IS NULL AND user_id = ?
          )
    """, (user_id, user_id))


def init_db(app):
    """Register teardown and create schema + seed slots if absent."""
    app.teardown_appcontext(close_db)

    with app.app_context():
        db = sqlite3.connect(app.config["DATABASE"])
        db.executescript(SCHEMA)
        ensure_slot_user_column(db)

        users = db.execute("SELECT user_id FROM users").fetchall()
        for row in users:
            ensure_user_slots(db, row[0])

        for row in users:
            sync_slot_occupancy(db, row[0])

        db.commit()
        db.close()

    # CLI helper: flask init-db
    @app.cli.command("init-db")
    def init_db_command():
        """Drop and recreate all tables (dev only)."""
        db = sqlite3.connect(app.config["DATABASE"])
        db.executescript("DROP TABLE IF EXISTS parking_records;"
                         "DROP TABLE IF EXISTS vehicles;"
                         "DROP TABLE IF EXISTS parking_slots;"
                         "DROP TABLE IF EXISTS users;")
        db.executescript(SCHEMA)
        db.commit()
        db.close()
        click.echo("Database reset.")

    @app.cli.command("list-users")
    def list_users_command():
        """List registered usernames for account recovery."""
        with app.app_context():
            db = sqlite3.connect(current_app.config["DATABASE"])
            rows = db.execute("SELECT username, email FROM users ORDER BY user_id").fetchall()
            for username, email in rows:
                click.echo(f"{username} | {email}")
            db.close()

    @app.cli.command("reset-password")
    @click.argument("username")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def reset_password_command(username, password):
        """Reset a user's password from the CLI."""
        with app.app_context():
            db = sqlite3.connect(current_app.config["DATABASE"])
            username = username.strip().lower()
            row = db.execute("SELECT user_id FROM users WHERE username = ?", (username,)).fetchone()
            if not row:
                click.echo("User not found.")
                db.close()
                return

            hashed = generate_password_hash(password)
            db.execute("UPDATE users SET password = ? WHERE username = ?", (hashed, username))
            db.commit()
            db.close()
            click.echo(f"Password reset for {username}.")