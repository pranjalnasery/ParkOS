"""
WSGI entry point.
Run with: python run.py
"""
import os

from parking_system.app import create_app

app = create_app()

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    app.run(debug=True, host=host, port=port)