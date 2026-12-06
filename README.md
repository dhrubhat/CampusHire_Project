# CampusHire — Online Internship & Placement Automation Platform

CampusHire is a modular, full-stack Flask web application for managing campus internships and placements with Role-Based Access Control (RBAC), automated eligibility & offer-cap enforcement, interview clash detection, background Gmail SMTP notifications with `.ics` calendar invites, and NAAC/NIRF reporting.

## User Roles
- **Student:** Academic profile & `.pdf`/`.docx` resume upload (<= 2 MB) with ATS analysis, real-time eligibility gap explainer, 1-click apply, 0–100 Placement Readiness Scorecard, live application pipeline, and post-interview feedback submission.
- **Recruiter:** Company drive management, applicant review, status transitions, interview scheduling, and bulk shortlist CSV import.
- **TPO Admin:** Centralized oversight of companies, drives, resume verification, 1-click bulk CSV shortlisting, smart interview/drive calendar, and NAAC Criterion 5.2 / NIRF CSV reports.

## Tech Stack
- **Backend:** Python, Flask (`3.1.0`), Flask-SQLAlchemy (`3.1.1`), Flask-Login (`0.6.3`), Flask-WTF (`1.2.2`), Werkzeug (`3.1.3`)
- **Database:** MySQL (`PyMySQL==1.1.1`) via `DATABASE_URL` with automatic SQLite fallback (`instance/placement_tracker.db`)
- **Frontend:** Jinja2, Bootstrap 5, Tactile Claymorphism CSS (`static/css/style.css`, mobile-responsive)
- **Notifications:** Background `smtplib` + `EmailMessage` + `threading.Thread` with RFC-5545 `.ics` calendar invites

## Local Setup & Seeding
```bash
# 1. Create and activate virtual environment
python -m venv .venv
.venv\Scripts\activate   # Windows

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
copy .env.example .env   # Edit .env with your SECRET_KEY and optional Gmail SMTP credentials

# 4. Seed demo database
python seed.py

# 5. Run application
python app.py
```

## Running Tests
```bash
python -m unittest tests/test_app.py
```
