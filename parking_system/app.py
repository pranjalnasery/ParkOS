"""
Smart Parking Management System
Entry point — application factory pattern
"""
import os

from flask import Flask
from flask_login import LoginManager
from .config import Config
from .database import init_db
from CLI.models import User
from CLI.blueprints.auth import auth_bp
from CLI.blueprints.vehicles import vehicles_bp
from CLI.blueprints.parking import parking_bp
from CLI.blueprints.api import api_bp


def create_app(config_class=Config):
    app = Flask(__name__, template_folder=os.path.join(os.path.dirname(__file__), "..", "CLI", "templates"))
    app.config.from_object(config_class)

    # ── Extensions ──────────────────────────────────────────────────────────
    login_manager = LoginManager(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to access this page."
    login_manager.login_message_category = "warning"

    @login_manager.user_loader
    def load_user(user_id):
        return User.get_by_id(int(user_id))

    # ── Database ─────────────────────────────────────────────────────────────
    init_db(app)

    # ── Blueprints ───────────────────────────────────────────────────────────
    app.register_blueprint(auth_bp)
    app.register_blueprint(vehicles_bp)
    app.register_blueprint(parking_bp)
    app.register_blueprint(api_bp, url_prefix="/api/v1")

    return app