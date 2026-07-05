"""
Configuration management.
Values are read from environment variables with safe defaults for development.
In production, set these via a .env file or your deployment platform.
"""
import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "change-me-in-production-please")
    DATABASE = os.environ.get("DATABASE_PATH", "parking.db")
    DEBUG = os.environ.get("FLASK_DEBUG", "false").lower() == "true"

    # Parking fee rates (₹/hour)
    RATES = {
        "Car":   20,
        "Bike":  10,
        "Truck": 30,
    }

    # Minimum billable hour
    MIN_HOURS = 1