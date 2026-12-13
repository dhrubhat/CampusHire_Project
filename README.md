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

## CampusHire v2 Features
- **F1 — Transparent Shortlist & Result Timeline:** Centralized `set_application_status` helper recording `ApplicationStatusHistory` vertical timelines, versioned `ShortlistVersion` publishing (v2+ requires `change_reason`), drive-closure guard against undecided applicants, and overdue result alerts on Admin & Recruiter dashboards.
- **F2 — Explainable Eligibility & What-If Simulator:** Structured eligibility breakdown (`expected` vs `actual` per rule), DB-configurable `PlacementPolicy` (offer cap + 2× upgrade rule), and read-only What-If Simulator on the student profile page.
- **F3 — Application Tracker with Resume Versions:** Multiple `Resume` versions per student (up to 5) with ATS scoring, version selection on apply, private notes, and `follow_up_on` reminder notifications.
- **F4 — Recruiter Result Deadlines & Offer-to-Joining Tracker:** Required `result_deadline` on drives, `Offer` lifecycle (`Offered`, `Accepted`, `Declined`, `Joined`, `Delayed`) with policy enforcement on acceptance.
- **F5 — Audit Trail & Fairness Report:** Immutable `AuditLog` for admin overrides, shortlist publishes, policy edits, and recruiter resume downloads, plus branch/CGPA-band fairness report and CSV export.
- **F6 — Job-Match Score & Skill-Gap:** Deterministic `match_resume_to_job` scoring with matched/missing skills and top-3 improvement tips per drive.
- **F7 — Interview Clash Detection & ICS Calendar:** Automatic overlap detection when scheduling interviews and `.ics` calendar download for students.
- **F8 — Student Query Desk:** Tracked student grievances (`Query` / `QueryReply`) with admin responses and opt-in Public FAQs on `/user-guide`.

## Security Checklist (F9)
- [x] Server-side role checks (`@student_required`, `@recruiter_required`, `@admin_required` in `utils/decorators.py`), verified by role-isolation tests.
- [x] Password hashing via `werkzeug.security.generate_password_hash` / `check_password_hash`, plus signed password-reset tokens with 1-hour expiry (`itsdangerous.URLSafeTimedSerializer`).
- [x] CSRF protection enabled globally via `Flask-WTF` (`CSRFProtect`) on all POST forms; `SESSION_COOKIE_HTTPONLY=True` and `SESSION_COOKIE_SAMESITE="Lax"`.
- [x] Resume upload hardening: `.pdf` / `.docx` allow-list, 2 MB `MAX_CONTENT_LENGTH` cap, random UUID-prefixed filenames stored in `instance/uploads/resumes` (outside `static/`).
- [x] Parameterised SQLAlchemy ORM queries throughout and Jinja2 auto-escaping on all templates.
- [x] Custom `400`, `403`, `404`, and `500` error pages (`templates/errors/`).
- [x] Recruiter isolation: recruiters can only view applicants, download resumes, and manage drives belonging to their own company.
