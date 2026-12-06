"""
CampusHire - Main Application Entry Point.
Creates application instance using the campushire application factory.
"""
import os
from campushire import create_app
from campushire.extensions import db, csrf, login_manager

app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    app.run(debug=True, host="127.0.0.1", port=port)
