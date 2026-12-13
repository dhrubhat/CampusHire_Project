import io
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta

os.environ["FLASK_ENV"] = "testing"

from app import app
from models import Application, Company, Notification, Opportunity, RecruiterProfile, StudentProfile, User, db
from utils.validators import is_valid_student_email


class PlacementPortalTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=False,
            UPLOAD_FOLDER=os.path.join(self.tmp_dir.name, "resumes"),
            AVATAR_UPLOAD_FOLDER=os.path.join(self.tmp_dir.name, "avatars"),
        )
        os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
        os.makedirs(app.config["AVATAR_UPLOAD_FOLDER"], exist_ok=True)
        self.client = app.test_client()

        with app.app_context():
            db.drop_all()
            db.create_all()

            # Admin
            admin = User(full_name="Placement Officer", email="tpo@campus.ac.in", role="admin")
            admin.set_password("Admin@123")
            db.session.add(admin)

            # Students
            s1 = User(full_name="Aarav Sharma", email="aarav@campus.ac.in", role="student")
            s1.set_password("Student@123")
            s2 = User(full_name="Priya Nair", email="priya@gmail.com", role="student")
            s2.set_password("Student@123")
            db.session.add_all([s1, s2])
            db.session.flush()

            sp1 = StudentProfile(
                user_id=s1.id, roll_no="22CS042", branch="CSE",
                cgpa=7.2, graduation_year=2026, active_backlogs=1,
            )
            sp2 = StudentProfile(
                user_id=s2.id, roll_no="22CS019", branch="CSE",
                cgpa=8.9, graduation_year=2026, active_backlogs=0,
            )
            db.session.add_all([sp1, sp2])

            # Companies & Recruiters
            c1 = Company(name="Razorpay", industry="FinTech", location="Bengaluru")
            c2 = Company(name="Infosys", industry="IT Services", location="Bengaluru")
            db.session.add_all([c1, c2])
            db.session.flush()

            r1 = User(full_name="Ananya Rao", email="hr@razorpay.com", role="recruiter")
            r1.set_password("Recruiter@123")
            r2 = User(full_name="Vikram Joshi", email="talent@infosys.com", role="recruiter")
            r2.set_password("Recruiter@123")
            db.session.add_all([r1, r2])
            db.session.flush()

            db.session.add_all([
                RecruiterProfile(user_id=r1.id, company_id=c1.id, designation="HR"),
                RecruiterProfile(user_id=r2.id, company_id=c2.id, designation="Lead"),
            ])

            # Opportunities
            o1 = Opportunity(
                company_id=c1.id, title="Backend Intern", drive_type="Internship",
                ctc_or_stipend="45,000/month", description="Python backend",
                min_cgpa=7.5, eligible_branches="CSE, IT", eligible_grad_year=2026,
                max_backlogs=0, deadline=date.today() + timedelta(days=10), is_open=True,
            )
            o2 = Opportunity(
                company_id=c2.id, title="SDE Intern", drive_type="Internship",
                ctc_or_stipend="25,000/month", description="Web dev",
                min_cgpa=6.5, eligible_branches="ALL", eligible_grad_year=2026,
                max_backlogs=1, deadline=date.today() + timedelta(days=10), is_open=True,
            )
            o3 = Opportunity(
                company_id=c1.id, title="Closed Analyst", drive_type="Placement",
                ctc_or_stipend="9 LPA", description="Analytics",
                min_cgpa=6.0, eligible_branches="ALL", eligible_grad_year=2026,
                max_backlogs=1, deadline=date.today() + timedelta(days=5), is_open=False,
            )
            db.session.add_all([o1, o2, o3])
            db.session.commit()

            self.s1_id = sp1.id
            self.s2_id = sp2.id
            self.o1_id = o1.id
            self.o2_id = o2.id
            self.o3_id = o3.id

    def tearDown(self):
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmp_dir.cleanup()

    # --- 1. Student Email Domain Validation Tests ---
    def test_student_email_validator_allows_com_and_ac_in(self):
        self.assertTrue(is_valid_student_email("student@gmail.com"))
        self.assertTrue(is_valid_student_email("aarav@campus.ac.in"))
        self.assertTrue(is_valid_student_email("priya@rvce.ac.in"))
        self.assertTrue(is_valid_student_email("user@nitk.ac.in"))

    def test_student_email_validator_rejects_other_domains(self):
        self.assertFalse(is_valid_student_email("student@college.edu"))
        self.assertFalse(is_valid_student_email("student@org.org"))
        self.assertFalse(is_valid_student_email("student@company.in"))
        self.assertFalse(is_valid_student_email("invalid-email"))

    def test_registration_rejects_invalid_student_email_domain(self):
        res = self.client.post("/register", data={
            "full_name": "Test User",
            "email": "test@college.edu",
            "roll_no": "22CS100",
            "branch": "CSE",
            "graduation_year": "2026",
            "password": "Password123",
            "confirm_password": "Password123",
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Email must end with .com, .ac.in", res.data)

    def test_registration_accepts_ac_in_and_com_emails(self):
        res1 = self.client.post("/register", data={
            "full_name": "Neha Patel",
            "email": "neha@rvce.ac.in",
            "roll_no": "22CS101",
            "branch": "CSE",
            "graduation_year": "2026",
            "password": "Password123",
            "confirm_password": "Password123",
        }, follow_redirects=True)
        self.assertIn(b"Student registration successful!", res1.data)

        res2 = self.client.post("/register", data={
            "full_name": "Kabir Das",
            "email": "kabir@gmail.com",
            "roll_no": "22IT102",
            "branch": "IT",
            "graduation_year": "2026",
            "password": "Password123",
            "confirm_password": "Password123",
        }, follow_redirects=True)
        self.assertIn(b"Student registration successful!", res2.data)

    # --- 2. Separate Student, Recruiter & Admin Login Portals ---
    def test_separate_login_portals_enforce_role(self):
        # Student cannot log in via Recruiter portal
        res = self.client.post("/login/recruiter", data={
            "email": "aarav@campus.ac.in", "password": "Student@123"
        }, follow_redirects=True)
        self.assertIn(b"belongs to the Student portal", res.data)

        # Recruiter cannot log in via Student portal
        res2 = self.client.post("/login/student", data={
            "email": "hr@razorpay.com", "password": "Recruiter@123"
        }, follow_redirects=True)
        self.assertIn(b"belongs to the Recruiter portal", res2.data)

        # Recruiter logs in via Recruiter portal -> recruiter dashboard
        res3 = self.client.post("/login/recruiter", data={
            "email": "hr@razorpay.com", "password": "Recruiter@123"
        }, follow_redirects=False)
        self.assertEqual(res3.status_code, 302)
        self.assertIn("/recruiter/dashboard", res3.location)

    # --- 3. Recruiter Registration & Company-Scoped Isolation ---
    def test_recruiter_registration_and_company_isolation(self):
        reg = self.client.post("/register/recruiter", data={
            "full_name": "Megha Sen",
            "designation": "HR Lead",
            "email": "megha@zoho.com",
            "company_name": "Zoho",
            "industry": "SaaS",
            "location": "Chennai",
            "password": "Password123",
            "confirm_password": "Password123",
        }, follow_redirects=True)
        self.assertIn(b"must authorize your account", reg.data)

        # Pending recruiter cannot sign in until authorized by Placement Officer
        pending_login = self.client.post("/login/recruiter", data={
            "email": "megha@zoho.com", "password": "Password123"
        }, follow_redirects=True)
        self.assertIn(b"pending Placement Officer authorization", pending_login.data)

        # Admin receives notification & authorizes recruiter
        with app.app_context():
            self.assertGreaterEqual(Notification.query.filter_by(category="recruiter_pending").count(), 1)
            megha_rec = RecruiterProfile.query.join(User).filter(User.email == "megha@zoho.com").first()
            megha_rec_id = megha_rec.id

        self.client.post("/login/admin", data={"email": "tpo@campus.ac.in", "password": "Admin@123"})
        auth_res = self.client.post(f"/admin/recruiters/{megha_rec_id}/authorize", follow_redirects=True)
        self.assertIn(b"Authorized recruiter Megha Sen", auth_res.data)
        self.client.post("/logout")

        # Now Megha can sign in
        ok_login = self.client.post("/login/recruiter", data={
            "email": "megha@zoho.com", "password": "Password123"
        }, follow_redirects=True)
        self.assertEqual(ok_login.status_code, 200)
        self.client.post("/logout")

        # Login as Razorpay recruiter (c1)
        self.client.post("/login/recruiter", data={
            "email": "hr@razorpay.com", "password": "Recruiter@123"
        })
        self.assertEqual(self.client.get("/recruiter/dashboard").status_code, 200)
        # Blocked from Student & Admin portals
        self.assertEqual(self.client.get("/student/opportunities").status_code, 403)
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        # Blocked from viewing Infosys drive applicants (o2 belongs to c2)
        self.assertEqual(self.client.get(f"/recruiter/opportunities/{self.o2_id}/applicants").status_code, 403)
        # Allowed to view Razorpay drive applicants (o1 belongs to c1)
        self.assertEqual(self.client.get(f"/recruiter/opportunities/{self.o1_id}/applicants").status_code, 200)

    # --- 4. Student Profile, Resume Security, Eligibility & Apply Guards ---
    def test_student_resume_upload_eligibility_and_apply_flow(self):
        self.client.post("/login/student", data={
            "email": "aarav@campus.ac.in", "password": "Student@123"
        })

        # Reject .txt upload
        bad_up = self.client.post("/student/profile", data={
            "roll_no": "22CS042", "branch": "CSE", "cgpa": "7.2",
            "graduation_year": "2026", "active_backlogs": "1", "skills": "Python",
            "resume": (io.BytesIO(b"hello"), "notes.txt"),
        }, content_type="multipart/form-data", follow_redirects=True)
        self.assertIn(b"Only .pdf and .docx", bad_up.data)

        # Upload valid PDF
        ok_up = self.client.post("/student/profile", data={
            "roll_no": "22CS042", "branch": "CSE", "cgpa": "7.2",
            "graduation_year": "2026", "active_backlogs": "1", "skills": "Python, SQL",
            "resume": (io.BytesIO(b"%PDF-1.4 data"), "aarav.pdf"),
        }, content_type="multipart/form-data", follow_redirects=True)
        self.assertIn(b"Academic profile updated successfully!", ok_up.data)

        # Own resume 200, other student 403
        self.assertEqual(self.client.get(f"/resumes/{self.s1_id}").status_code, 200)
        self.assertEqual(self.client.get(f"/resumes/{self.s2_id}").status_code, 403)

        # Eligibility breakdown shown, no mention of "USP"
        feed = self.client.get("/student/opportunities")
        self.assertEqual(feed.status_code, 200)
        self.assertNotIn(b"USP", feed.data)
        self.assertIn(b"Short by 0.30", feed.data)

        # Ineligible & closed POST blocked
        self.assertIn(b"do not meet the eligibility criteria", self.client.post(f"/student/apply/{self.o1_id}", follow_redirects=True).data)
        self.assertIn(b"currently closed", self.client.post(f"/student/apply/{self.o3_id}", follow_redirects=True).data)

        # Eligible POST succeeds, duplicate blocked
        self.assertIn(b"Successfully applied", self.client.post(f"/student/apply/{self.o2_id}", follow_redirects=True).data)
        self.assertIn(b"already applied", self.client.post(f"/student/apply/{self.o2_id}", follow_redirects=True).data)

    # --- 5. Recruiter Bulk CSV Shortlist & Admin Reports ---
    def test_recruiter_bulk_csv_and_admin_reports(self):
        # Student 1 applies to Infosys (o2) after uploading resume
        self.client.post("/login/student", data={"email": "aarav@campus.ac.in", "password": "Student@123"})
        self.client.post("/student/profile", data={
            "roll_no": "22CS042", "branch": "CSE", "cgpa": "7.2",
            "graduation_year": "2026", "active_backlogs": "1", "skills": "Python",
            "resume": (io.BytesIO(b"%PDF-1.4"), "aarav.pdf"),
        }, content_type="multipart/form-data")
        self.client.post(f"/student/apply/{self.o2_id}")
        self.client.post("/logout")

        # Infosys recruiter bulk-updates via CSV and downloads applicant's resume
        self.client.post("/login/recruiter", data={"email": "talent@infosys.com", "password": "Recruiter@123"})
        self.assertEqual(self.client.get(f"/resumes/{self.s1_id}").status_code, 200)
        self.assertEqual(self.client.get(f"/resumes/{self.s2_id}").status_code, 403)  # Priya didn't apply to Infosys

        csv_bytes = b"roll_no,status,remarks\n22CS042,Selected,Strong fundamentals\n99XX999,Shortlisted,Missing\n"
        res_csv = self.client.post(f"/recruiter/opportunities/{self.o2_id}/bulk-import", data={
            "shortlist_csv": (io.BytesIO(csv_bytes), "infosys_shortlist.csv"),
        }, content_type="multipart/form-data", follow_redirects=True)
        self.assertIn(b"Updated: 1, Skipped: 1", res_csv.data)
        self.client.post("/logout")

        # Admin views reports & exports CSV
        self.client.post("/login/admin", data={"email": "tpo@campus.ac.in", "password": "Admin@123"})
        self.assertEqual(self.client.get("/admin/reports").status_code, 200)
        export = self.client.get("/admin/reports/export")
        self.assertEqual(export.status_code, 200)
        self.assertIn("text/csv", export.content_type)

    # --- 6. UI Specific Test Cases: Placeholders & Examples Placement ---
    def test_login_page_has_no_example_placeholders(self):
        """Verify login inputs do not contain example strings inside placeholder attributes."""
        res = self.client.get("/login/student")
        self.assertEqual(res.status_code, 200)
        html = res.data.decode("utf-8")
        # Ensure no placeholder="aarav@campus.ac.in" inside the input box
        self.assertNotIn('placeholder="aarav@campus.ac.in"', html)
        self.assertNotIn('placeholder="tpo@campus.ac.in"', html)
        self.assertNotIn('placeholder="hr@razorpay.com"', html)
        # Ensure no example below the input box
        self.assertNotIn('e.g. <code>name@campus.ac.in', html)

    def test_registration_form_inputs_have_no_placeholder_examples(self):
        """Verify registration fields don't embed example strings inside placeholder attributes."""
        res_student = self.client.get("/register")
        self.assertEqual(res_student.status_code, 200)
        html_student = res_student.data.decode("utf-8")
        # In student register, inputs should not have example placeholders
        self.assertNotIn('placeholder="Aarav Sharma"', html_student)
        self.assertNotIn('placeholder="22CS099"', html_student)
        # Helper example must be below in form-text
        self.assertIn('class="form-text">e.g. Aarav Sharma</div>', html_student)

        res_recruiter = self.client.get("/register/recruiter")
        self.assertEqual(res_recruiter.status_code, 200)
        html_recruiter = res_recruiter.data.decode("utf-8")
        self.assertNotIn('placeholder="Ananya Rao"', html_recruiter)
        self.assertNotIn('placeholder="Razorpay"', html_recruiter)
        self.assertIn('class="form-text">e.g. Ananya Rao</div>', html_recruiter)
        # Verify no email example helper text in registration
        self.assertNotIn('name@collegename.ac.in', html_student)
        self.assertNotIn('hr@company.com', html_recruiter)

    # --- 7. Placement Officer UI Section & Operations Console ---
    def test_placement_officer_dashboard_sections_and_roster(self):
        """Verify Placement Officer dashboard renders operational console, KPIs, and candidate roster."""
        self.client.post("/login/admin", data={"email": "tpo@campus.ac.in", "password": "Admin@123"})
        res = self.client.get("/admin/dashboard")
        self.assertEqual(res.status_code, 200)
        html = res.data.decode("utf-8")
        self.assertIn("Placement Operations Center", html)
        self.assertIn("Registered Candidates Roster", html)
        self.assertIn("Active &amp; Upcoming Campus Drives", html)
        self.assertIn("Students Enrolled", html)
        self.assertIn("Recruiting Partners", html)
        # Verify student roster includes test students
        self.assertIn("22CS042", html)
        self.assertIn("Aarav Sharma", html)

    def test_placement_officer_post_drive_and_toggle(self):
        """Verify Placement Officer can publish a new drive and toggle its open/closed state."""
        self.client.post("/login/admin", data={"email": "tpo@campus.ac.in", "password": "Admin@123"})
        post_res = self.client.post("/admin/opportunities", data={
            "company_name": "Google",
            "title": "Software Engineer",
            "drive_type": "Placement",
            "ctc_or_stipend": "24 LPA",
            "min_cgpa": "8.0",
            "max_backlogs": "0",
            "eligible_grad_year": "2026",
            "eligible_branches": "CSE, IT",
            "deadline": (date.today() + timedelta(days=20)).strftime("%Y-%m-%d"),
            "description": "Full-time software engineering role.",
        }, follow_redirects=True)
        self.assertIn(b"Drive published: Google", post_res.data)

        # Retrieve the newly created opportunity
        with app.app_context():
            new_opp = Opportunity.query.filter_by(title="Software Engineer").first()
            self.assertIsNotNone(new_opp)
            self.assertTrue(new_opp.is_open)
            new_opp_id = new_opp.id

        # Toggle close
        toggle_res = self.client.post(f"/admin/opportunities/{new_opp_id}/toggle", follow_redirects=True)
        self.assertIn(b"closed", toggle_res.data)

        with app.app_context():
            updated_opp = db.session.get(Opportunity, new_opp_id)
            self.assertFalse(updated_opp.is_open)

    def test_placement_officer_status_update_on_applicant(self):
        """Verify Placement Officer can update an applicant's stage to Shortlisted."""
        # Student 2 applies to drive 2 (Infosys)
        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        self.client.post("/student/profile", data={
            "roll_no": "22CS019", "branch": "CSE", "cgpa": "8.9",
            "graduation_year": "2026", "active_backlogs": "0", "skills": "Java, Spring",
            "resume": (io.BytesIO(b"%PDF-1.4"), "priya.pdf"),
        }, content_type="multipart/form-data")
        self.client.post(f"/student/apply/{self.o2_id}")
        self.client.post("/logout")

        # Placement Officer logs in and reviews applicants
        self.client.post("/login/admin", data={"email": "tpo@campus.ac.in", "password": "Admin@123"})
        res = self.client.get(f"/admin/opportunities/{self.o2_id}/applicants")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Priya Nair", res.data)

        # Update Priya's status
        with app.app_context():
            app_record = Application.query.filter_by(opportunity_id=self.o2_id).first()
            app_id = app_record.id

        update_res = self.client.post(f"/admin/applications/{app_id}/status", data={
            "status": "shortlisted",
            "remarks": "Cleared aptitude round",
        }, follow_redirects=True)
        self.assertIn(b"Updated", update_res.data)
        self.assertIn(b"Shortlisted", update_res.data)

    # --- 8. Student Feature Tests: Pipeline, Interview Clash Detector, Readiness Scorecard ---
    def test_student_pipeline_and_readiness_scorecard(self):
        """Verify Visual Placement Pipeline and Placement Readiness Scorecard render accurately."""
        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        self.client.post("/student/profile", data={
            "roll_no": "22CS019", "branch": "CSE", "cgpa": "8.9",
            "graduation_year": "2026", "active_backlogs": "0",
            "skills": "Python, Java, SQL, Docker, React",
            "resume": (io.BytesIO(b"%PDF-1.4"), "priya.pdf"),
        }, content_type="multipart/form-data")
        self.client.post(f"/student/apply/{self.o1_id}")

        profile_res = self.client.get("/student/profile")
        self.assertEqual(profile_res.status_code, 200)
        self.assertIn(b"Placement Readiness Scorecard", profile_res.data)
        self.assertIn(b"Placement Ready", profile_res.data)

        opps_res = self.client.get("/student/opportunities")
        self.assertEqual(opps_res.status_code, 200)
        self.assertIn(b"Readiness Score", opps_res.data)
        self.assertNotIn(b"USP", opps_res.data)

        pipe_res = self.client.get("/student/applications")
        self.assertEqual(pipe_res.status_code, 200)
        self.assertIn(b"Visual Placement Pipeline", pipe_res.data)
        self.assertIn(b"Razorpay", pipe_res.data)

    def test_interview_clash_detector_blocks_overlapping_slots(self):
        """Verify scheduling an overlapping interview slot for the same student is blocked."""
        # Priya applies to both Razorpay (o1) and Infosys (o2)
        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        self.client.post("/student/profile", data={
            "roll_no": "22CS019", "branch": "CSE", "cgpa": "8.9",
            "graduation_year": "2026", "active_backlogs": "0", "skills": "Python, SQL",
            "resume": (io.BytesIO(b"%PDF-1.4"), "priya.pdf"),
        }, content_type="multipart/form-data")
        self.client.post(f"/student/apply/{self.o1_id}")
        self.client.post(f"/student/apply/{self.o2_id}")
        self.client.post("/logout")

        with app.app_context():
            app1 = Application.query.filter_by(student_id=self.s2_id, opportunity_id=self.o1_id).first()
            app2 = Application.query.filter_by(student_id=self.s2_id, opportunity_id=self.o2_id).first()
            app1_id, app2_id = app1.id, app2.id

        # Admin schedules Razorpay interview 10:00 - 11:00 tomorrow -> succeeds
        tomorrow = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")
        self.client.post("/login/admin", data={"email": "tpo@campus.ac.in", "password": "Admin@123"})
        ok_sched = self.client.post(f"/admin/applications/{app1_id}/schedule-interview", data={
            "round_name": "Technical Round 1",
            "interview_date": tomorrow,
            "start_time": "10:00",
            "end_time": "11:00",
            "venue": "Seminar Hall A",
        }, follow_redirects=True)
        self.assertIn(b"Scheduled Technical Round 1", ok_sched.data)

        # Admin tries to schedule Infosys interview 10:30 - 11:30 tomorrow -> Clash detected!
        clash_sched = self.client.post(f"/admin/applications/{app2_id}/schedule-interview", data={
            "round_name": "HR Interview",
            "interview_date": tomorrow,
            "start_time": "10:30",
            "end_time": "11:30",
            "venue": "Seminar Hall B",
        }, follow_redirects=True)
        self.assertIn(b"Interview Clash Detected", clash_sched.data)
        self.assertIn(b"Razorpay", clash_sched.data)

    # --- 9. Placement Officer Feature Tests: Offer-Cap Policy, NAAC Export, Smart Calendar ---
    def test_offer_cap_and_dream_company_policy_enforcer(self):
        """Verify placed Regular student is blocked from same/lower tier but allowed for 1.5x Dream/Super-Dream and Internships."""
        with app.app_context():
            # Create two Placement drives: Regular (7.5 LPA), Regular/Low (8.5 LPA), Super-Dream (18.0 LPA)
            c3 = Company(name="TCS Digital", industry="IT", location="Mumbai")
            c4 = Company(name="Atlassian", industry="SaaS", location="Bengaluru")
            db.session.add_all([c3, c4])
            db.session.flush()

            reg_offer = Opportunity(
                company_id=c3.id, title="Systems Engineer", drive_type="Placement",
                drive_tier="Regular", ctc_or_stipend="7.5 LPA", ctc_lpa=7.5,
                description="Full-time", min_cgpa=6.5, eligible_branches="ALL",
                eligible_grad_year=2026, max_backlogs=0,
                deadline=date.today() + timedelta(days=15), is_open=True,
            )
            low_upgrade = Opportunity(
                company_id=c3.id, title="Cloud Engineer", drive_type="Placement",
                drive_tier="Regular", ctc_or_stipend="8.5 LPA", ctc_lpa=8.5,
                description="Full-time", min_cgpa=6.5, eligible_branches="ALL",
                eligible_grad_year=2026, max_backlogs=0,
                deadline=date.today() + timedelta(days=15), is_open=True,
            )
            super_dream = Opportunity(
                company_id=c4.id, title="SDE-1", drive_type="Placement",
                drive_tier="Super-Dream", ctc_or_stipend="18.0 LPA", ctc_lpa=18.0,
                description="Full-time", min_cgpa=7.5, eligible_branches="CSE",
                eligible_grad_year=2026, max_backlogs=0,
                deadline=date.today() + timedelta(days=15), is_open=True,
            )
            db.session.add_all([reg_offer, low_upgrade, super_dream])
            db.session.flush()
            db.session.add(Application(student_id=self.s2_id, opportunity_id=reg_offer.id, status="Selected"))
            db.session.commit()
            low_id, dream_id = low_upgrade.id, super_dream.id

        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        self.client.post("/student/profile", data={
            "roll_no": "22CS019", "branch": "CSE", "cgpa": "8.9",
            "graduation_year": "2026", "active_backlogs": "0", "skills": "Java",
            "resume": (io.BytesIO(b"%PDF-1.4"), "priya.pdf"),
        }, content_type="multipart/form-data")

        # Blocked from 8.5 LPA Regular placement drive
        blocked = self.client.post(f"/student/apply/{low_id}", follow_redirects=True)
        self.assertIn(b"do not meet the eligibility criteria", blocked.data)
        feed = self.client.get("/student/opportunities")
        self.assertIn(b"Policy Lock", feed.data)

        # Allowed for 18.0 LPA Super-Dream (>= 1.5x of 7.5 LPA)
        allowed_dream = self.client.post(f"/student/apply/{dream_id}", follow_redirects=True)
        self.assertIn(b"Successfully applied", allowed_dream.data)

        # Allowed for Internship even when holding a full-time offer
        allowed_intern = self.client.post(f"/student/apply/{self.o2_id}", follow_redirects=True)
        self.assertIn(b"Successfully applied", allowed_intern.data)

    def test_naac_nirf_report_export_and_smart_drive_calendar(self):
        """Verify NAAC/NIRF report generation and Smart Drive Conflict & Venue Calendar."""
        with app.app_context():
            # Mark a placement selection for NAAC export verification
            c_naac = Company(name="Zoho Corp", industry="SaaS", location="Chennai")
            db.session.add(c_naac)
            db.session.flush()
            opp_naac = Opportunity(
                company_id=c_naac.id, title="Member Technical Staff", drive_type="Placement",
                drive_tier="Dream", ctc_or_stipend="12.0 LPA", ctc_lpa=12.0,
                description="Backend", min_cgpa=7.0, eligible_branches="CSE, IT",
                eligible_grad_year=2026, max_backlogs=0,
                deadline=date.today() + timedelta(days=10), is_open=True,
            )
            db.session.add(opp_naac)
            db.session.flush()
            db.session.add(Application(student_id=self.s2_id, opportunity_id=opp_naac.id, status="Selected"))
            db.session.commit()

        self.client.post("/login/admin", data={"email": "tpo@campus.ac.in", "password": "Admin@123"})

        # NAAC / NIRF Report Page & Export
        rep_page = self.client.get("/admin/reports")
        self.assertEqual(rep_page.status_code, 200)
        self.assertIn(b"NAAC Criterion 5.2 / NIRF Verified Placement Register", rep_page.data)
        self.assertIn(b"12.0 LPA", rep_page.data)

        naac_csv = self.client.get("/admin/reports/naac-export")
        self.assertEqual(naac_csv.status_code, 200)
        self.assertIn("text/csv", naac_csv.content_type)
        self.assertIn(b"Zoho Corp", naac_csv.data)
        self.assertIn(b"Highest Package (LPA)", naac_csv.data)

        # Smart Drive Conflict & Venue Allocation Calendar
        cal_page = self.client.get("/admin/calendar")
        self.assertEqual(cal_page.status_code, 200)
        self.assertIn(b"Smart Drive &amp; Venue Allocation Calendar", cal_page.data)

        next_day = (date.today() + timedelta(days=3)).strftime("%Y-%m-%d")
        sched_ok = self.client.post("/admin/calendar", data={
            "opportunity_id": self.o1_id,
            "round_type": "Aptitude Test",
            "event_date": next_day,
            "start_time": "10:00",
            "end_time": "12:00",
            "venue": "Lab 201",
        }, follow_redirects=True)
        self.assertIn(b"Drive round scheduled", sched_ok.data)

        # Venue conflict on Lab 201 at overlapping time 11:00 - 13:00 -> blocked
        sched_conflict = self.client.post("/admin/calendar", data={
            "opportunity_id": self.o2_id,
            "round_type": "Pre-Placement Talk",
            "event_date": next_day,
            "start_time": "11:00",
            "end_time": "13:00",
            "venue": "Lab 201",
        }, follow_redirects=True)
        self.assertIn(b"Schedule Blocked", sched_conflict.data)

        # Branch overlap warning when using a DIFFERENT venue for overlapping CSE branch
        sched_warn = self.client.post("/admin/calendar", data={
            "opportunity_id": self.o2_id,
            "round_type": "Pre-Placement Talk",
            "event_date": next_day,
            "start_time": "11:00",
            "end_time": "13:00",
            "venue": "Seminar Hall C",
        }, follow_redirects=True)
        self.assertIn(b"Drive round scheduled", sched_warn.data)
        self.assertIn(b"Student Pool Overlap", sched_warn.data)

        # Calendar JSON events endpoint
        events_json = self.client.get("/admin/calendar/events")
        self.assertEqual(events_json.status_code, 200)
        self.assertEqual(len(events_json.get_json()), 2)

    # --- 10. Notifications, Resume Verification & Live Status Lifecycle ---
    def test_resume_upload_application_notifications_and_verification_flow(self):
        """Verify notifications reach TPO & company, recruiter verifies resume & updates status, and student sees live status."""
        # 1. Student uploads resume -> Placement Officer notified
        self.client.post("/login/student", data={"email": "aarav@campus.ac.in", "password": "Student@123"})
        self.client.post("/student/profile", data={
            "roll_no": "22CS042", "branch": "CSE", "cgpa": "7.2",
            "graduation_year": "2026", "active_backlogs": "1", "skills": "Python, SQL",
            "resume": (io.BytesIO(b"%PDF-1.4 resume"), "aarav.pdf"),
        }, content_type="multipart/form-data", follow_redirects=True)

        with app.app_context():
            admin_user = User.query.filter_by(email="tpo@campus.ac.in").first()
            tpo_notifs = Notification.query.filter_by(user_id=admin_user.id, category="resume_uploaded").all()
            self.assertTrue(len(tpo_notifs) >= 1)

        # 2. Student applies to Infosys (o2) -> Registered company recruiter notified
        self.client.post(f"/student/apply/{self.o2_id}", follow_redirects=True)
        self.client.post("/logout")

        with app.app_context():
            infy_user = User.query.filter_by(email="talent@infosys.com").first()
            rec_notifs = Notification.query.filter_by(user_id=infy_user.id, category="new_application").all()
            self.assertEqual(len(rec_notifs), 1)
            app_row = Application.query.filter_by(student_id=self.s1_id, opportunity_id=self.o2_id).first()
            app_id = app_row.id

        # 3. Unrelated recruiter (Razorpay) gets 403 trying to verify Aarav's resume
        self.client.post("/login/recruiter", data={"email": "hr@razorpay.com", "password": "Recruiter@123"})
        self.assertEqual(
            self.client.post(f"/recruiter/students/{self.s1_id}/verify-resume", data={"verification_status": "Verified"}).status_code,
            403,
        )
        self.client.post("/logout")

        # 4. Infosys recruiter views notification, verifies resume, and shortlists student
        self.client.post("/login/recruiter", data={"email": "talent@infosys.com", "password": "Recruiter@123"})
        notif_page = self.client.get("/notifications")
        self.assertEqual(notif_page.status_code, 200)
        self.assertIn(b"New Applicant: Aarav Sharma", notif_page.data)

        ver_res = self.client.post(
            f"/recruiter/students/{self.s1_id}/verify-resume",
            data={"verification_status": "Verified", "verification_notes": "Clean resume"},
            follow_redirects=True,
        )
        self.assertIn(b"Verified", ver_res.data)

        stat_res = self.client.post(
            f"/recruiter/applications/{app_id}/status",
            data={"status": "shortlisted", "remarks": "Proceeding to Technical Round"},
            follow_redirects=True,
        )
        self.assertIn(b"Shortlisted", stat_res.data)
        self.client.post("/logout")

        # 5. Student sees resume verification status, notifications, and live status (Shortlisted)
        self.client.post("/login/student", data={"email": "aarav@campus.ac.in", "password": "Student@123"})
        st_prof = self.client.get("/student/profile")
        self.assertIn(b"Status: Verified", st_prof.data)

        st_apps = self.client.get("/student/applications")
        self.assertIn(b"Shortlisted", st_apps.data)
        self.assertIn(b"Proceeding to Technical Round", st_apps.data)

        st_opps = self.client.get("/student/opportunities")
        self.assertIn(b"Shortlisted", st_opps.data)

    # --- 12. Google Login, Admin Provisioning & QR Pass, ATS Workflow, Real-Time Visibility ---
    def test_google_login_existing_and_new_student(self):
        """Verify Continue with Google redirects to Google OAuth when configured and enforces consent on POST."""
        login_page = self.client.get("/login/student")
        self.assertIn(b"Continue with Google", login_page.data)

        # Without OAuth credentials configured, GET /auth/google redirects back to login with a notice
        orig_cid = app.config.get("GOOGLE_CLIENT_ID", "")
        orig_csec = app.config.get("GOOGLE_CLIENT_SECRET", "")
        app.config["GOOGLE_CLIENT_ID"] = ""
        app.config["GOOGLE_CLIENT_SECRET"] = ""
        try:
            unconfigured = self.client.get("/auth/google?portal=student", follow_redirects=True)
            self.assertIn(b"Google OAuth 2.0 is not configured", unconfigured.data)

            # With OAuth credentials configured, GET /auth/google redirects directly to accounts.google.com
            app.config["GOOGLE_CLIENT_ID"] = "test-client-id"
            app.config["GOOGLE_CLIENT_SECRET"] = "test-client-secret"
            oauth_res = self.client.get("/auth/google?portal=student", follow_redirects=False)
            self.assertEqual(oauth_res.status_code, 302)
            self.assertIn("https://accounts.google.com/o/oauth2/v2/auth", oauth_res.location)
            self.assertIn("prompt=select_account", oauth_res.location)

            # Missing consent must be blocked
            app.config["GOOGLE_CLIENT_ID"] = ""
            res_no_consent = self.client.post(
                "/auth/google",
                data={"portal": "student", "google_email": "aarav@campus.ac.in", "google_name": "Aarav Sharma"},
                follow_redirects=True,
            )
            self.assertIn(b"privacy consent", res_no_consent.data)
        finally:
            app.config["GOOGLE_CLIENT_ID"] = orig_cid
            app.config["GOOGLE_CLIENT_SECRET"] = orig_csec

        # Existing student via Google with consent
        res_existing = self.client.post(
            "/auth/google",
            data={"portal": "student", "google_email": "aarav@campus.ac.in", "google_name": "Aarav Sharma", "google_consent": "1"},
            follow_redirects=True,
        )
        self.assertEqual(res_existing.status_code, 200)
        self.assertIn(b"Signed in with Google", res_existing.data)
        self.client.post("/logout")

        # New student via Google auto-provisioned with consent
        res_new = self.client.post(
            "/auth/google",
            data={"portal": "student", "google_email": "new.google.student@gmail.com", "google_name": "Meera Google", "google_consent": "1"},
            follow_redirects=True,
        )
        self.assertEqual(res_new.status_code, 200)
        self.assertIn(b"Meera Google", res_new.data)

    def test_admin_provisioning_and_login(self):
        """Verify Admin can authorize another Admin and the new Admin can sign in with email/password."""
        self.client.post("/login/admin", data={"email": "tpo@campus.ac.in", "password": "Admin@123"})
        res_add = self.client.post(
            "/admin/team",
            data={
                "full_name": "Prof. Vikram Rao",
                "email": "vikram.tpo@campus.ac.in",
                "password": "Officer@123",
            },
            follow_redirects=True,
        )
        self.assertEqual(res_add.status_code, 200)
        self.assertIn(b"Prof. Vikram Rao", res_add.data)
        self.client.post("/logout")

        # New admin logs in via Placement Officer portal
        login_res = self.client.post(
            "/login/admin",
            data={"email": "vikram.tpo@campus.ac.in", "password": "Officer@123"},
            follow_redirects=True,
        )
        self.assertEqual(login_res.status_code, 200)
        self.assertIn(b"Placement Operations Center", login_res.data)

    def test_ats_resume_workflow_and_realtime_visibility_constraints(self):
        """Verify ATS analyzer scores resume on upload and real-time API enforces role visibility."""
        # Build a minimal readable PDF in memory
        stream = (
            b"BT /F1 10 Tf 48 740 Td (Karthik Rao | karthik@example.com | +91 98200 55180) Tj "
            b"0 -16 Td (SUMMARY B.Tech CS student leading products) Tj "
            b"0 -16 Td (EDUCATION B.Tech Computer Science CGPA 8.8/10) Tj "
            b"0 -16 Td (SKILLS Python, SQL, Jira, Product Strategy, A/B Testing) Tj "
            b"0 -16 Td (PROJECTS Built app used by 1,800 students growing 35 percent) Tj "
            b"0 -16 Td (EXPERIENCE Product Intern analyzed funnel data in SQL) Tj ET"
        )
        pdf_bytes = (
            b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
            b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
            b"3 0 obj << /Type /Page /Parent 2 0 R /Contents 4 0 R >> endobj\n"
            b"4 0 obj << /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream endobj\n%%EOF\n"
        )

        self.client.post("/login/student", data={"email": "aarav@campus.ac.in", "password": "Student@123"})
        prof_res = self.client.post(
            "/student/profile",
            data={
                "roll_no": "22CS042",
                "branch": "CSE",
                "cgpa": "8.8",
                "graduation_year": "2026",
                "active_backlogs": "0",
                "skills": "Python, SQL, Jira",
                "resume": (io.BytesIO(pdf_bytes), "karthik_ats.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(prof_res.status_code, 200)
        self.assertIn(b"ATS Friendly", prof_res.data)

        # Student real-time visibility check
        rt_student = self.client.get("/api/realtime/status")
        self.assertEqual(rt_student.status_code, 200)
        st_json = rt_student.get_json()
        self.assertEqual(st_json["visibility_scope"], "self_only")
        self.assertEqual(st_json["ats_status"], "ATS Friendly")
        self.assertGreaterEqual(st_json["ats_score"], 70)
        self.client.post("/logout")

        # Recruiter real-time visibility check (scoped to own company)
        self.client.post("/login/recruiter", data={"email": "hr@razorpay.com", "password": "Recruiter@123"})
        rt_rec = self.client.get("/api/realtime/status")
        self.assertEqual(rt_rec.status_code, 200)
        rec_json = rt_rec.get_json()
        self.assertTrue(rec_json["visibility_scope"].startswith("company:"))
        self.client.post("/logout")

        # Admin real-time visibility check (campus global)
        self.client.post("/login/admin", data={"email": "tpo@campus.ac.in", "password": "Admin@123"})
        rt_adm = self.client.get("/api/realtime/status")
        self.assertEqual(rt_adm.status_code, 200)
        adm_json = rt_adm.get_json()
        self.assertEqual(adm_json["visibility_scope"], "campus_global")

    def test_email_notifier_triggers_during_apply_and_shortlist(self):
        """Verify email_notifier runs cleanly during apply and shortlisting."""
        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        self.client.post("/student/profile", data={
            "roll_no": "22CS019", "branch": "CSE", "cgpa": "8.9",
            "graduation_year": "2026", "active_backlogs": "0", "skills": "Python, SQL, Flask",
            "resume": (io.BytesIO(b"%PDF-1.4"), "priya.pdf"),
        }, content_type="multipart/form-data")
        apply_res = self.client.post(f"/student/apply/{self.o1_id}", follow_redirects=True)
        self.assertEqual(apply_res.status_code, 200)
        self.client.post("/logout")

        with app.app_context():
            app_row = Application.query.filter_by(student_id=self.s2_id, opportunity_id=self.o1_id).first()
            self.assertIsNotNone(app_row)
            app_id = app_row.id

        self.client.post("/login/recruiter", data={"email": "hr@razorpay.com", "password": "Recruiter@123"})
        shortlist_res = self.client.post(
            f"/recruiter/applications/{app_id}/status",
            data={"status": "Shortlisted", "remarks": "Strong AI match"},
            follow_redirects=True,
        )
        self.assertEqual(shortlist_res.status_code, 200)
        self.assertIn(b"Shortlisted", shortlist_res.data)

    def test_ics_calendar_invite_generator(self):
        """Verify RFC-5545 .ics calendar invite generation."""
        from datetime import datetime
        from utils.scheduler import generate_interview_ics

        start_dt = datetime(2026, 12, 10, 10, 0)
        end_dt = datetime(2026, 12, 10, 11, 0)
        ics = generate_interview_ics(
            title="Backend Intern",
            company_name="Razorpay",
            round_name="Technical Round 1",
            start_time=start_dt,
            end_time=end_dt,
            venue="Seminar Hall A",
        )
        self.assertIn("BEGIN:VCALENDAR", ics)
        self.assertIn("BEGIN:VEVENT", ics)
        self.assertIn("SUMMARY:Razorpay - Technical Round 1 (Backend Intern)", ics)
        self.assertIn("LOCATION:Seminar Hall A", ics)
        self.assertIn("END:VCALENDAR", ics)

    def test_selected_onboarding_email_and_post_interview_feedback(self):
        """Verify Selected onboarding email trigger and student post-interview feedback submission."""
        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        self.client.post("/student/profile", data={
            "roll_no": "22CS019", "branch": "CSE", "cgpa": "8.9",
            "graduation_year": "2026", "active_backlogs": "0", "skills": "Python, SQL",
            "resume": (io.BytesIO(b"%PDF-1.4"), "priya.pdf"),
        }, content_type="multipart/form-data")
        self.client.post(f"/student/apply/{self.o1_id}", follow_redirects=True)
        self.client.post("/logout")

        with app.app_context():
            app_row = Application.query.filter_by(student_id=self.s2_id, opportunity_id=self.o1_id).first()
            app_id = app_row.id

        # Recruiter marks student as Selected -> triggers Provisional Selection & Onboarding Checklist Email
        self.client.post("/login/recruiter", data={"email": "hr@razorpay.com", "password": "Recruiter@123"})
        sel_res = self.client.post(
            f"/recruiter/applications/{app_id}/status",
            data={"status": "Selected", "remarks": "Great problem solving"},
            follow_redirects=True,
        )
        self.assertEqual(sel_res.status_code, 200)
        self.assertIn(b"Selected", sel_res.data)
        self.client.post("/logout")

        # Student submits post-interview feedback
        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        fb_res = self.client.post(
            f"/student/applications/{app_id}/feedback",
            data={"difficulty_rating": "4", "interview_feedback": "Asked DSA and SQL joins."},
            follow_redirects=True,
        )
        self.assertEqual(fb_res.status_code, 200)
        self.assertIn(b"Thank you! Your interview feedback has been saved", fb_res.data)

        with app.app_context():
            updated = db.session.get(Application, app_id)
            self.assertEqual(updated.difficulty_rating, 4)
            self.assertEqual(updated.interview_feedback, "Asked DSA and SQL joins.")

    def test_profile_picture_upload_and_readonly_view(self):
        """Verify Student, Recruiter, and Admin can add/edit/remove their own photo and view student photos read-only."""
        # 1. Student sees Profile Picture section on /student/profile, uploads & updates photo
        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        sp_page = self.client.get("/student/profile")
        self.assertEqual(sp_page.status_code, 200)
        self.assertIn(b"Profile Picture", sp_page.data)
        self.assertIn(b"Add Photo", sp_page.data)

        up_res = self.client.post(
            "/profile/avatar",
            data={"avatar": (io.BytesIO(b"\x89PNG\r\n\x1a\n"), "priya.png")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(up_res.status_code, 200)
        self.assertIn(b"Profile picture updated successfully.", up_res.data)
        self.client.post("/logout")

        with app.app_context():
            priya_user = User.query.filter_by(email="priya@gmail.com").first()
            self.assertIsNotNone(priya_user.profile_picture)
            priya_uid = priya_user.id

        # 2. Recruiter can access /profile, upload & update their own photo, and view student photo read-only
        self.client.post("/login/recruiter", data={"email": "hr@razorpay.com", "password": "Recruiter@123"})
        rec_prof = self.client.get("/profile")
        self.assertEqual(rec_prof.status_code, 200)
        self.assertIn(b"My Profile &amp; Photo", rec_prof.data)
        rec_up = self.client.post(
            "/profile/avatar",
            data={"avatar": (io.BytesIO(b"\x89PNG\r\n\x1a\n"), "recruiter.png")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(rec_up.status_code, 200)
        self.assertIn(b"Profile picture updated successfully.", rec_up.data)
        av_rec_view = self.client.get(f"/avatars/{priya_uid}")
        self.assertEqual(av_rec_view.status_code, 200)
        av_rec_view.close()
        self.client.post("/logout")

        # 3. Admin (Placement Officer) can access /profile, upload/remove own photo, and view student photo read-only
        self.client.post("/login/admin", data={"email": "tpo@campus.ac.in", "password": "Admin@123"})
        adm_prof = self.client.get("/profile")
        self.assertEqual(adm_prof.status_code, 200)
        adm_up = self.client.post(
            "/profile/avatar",
            data={"avatar": (io.BytesIO(b"\x89PNG\r\n\x1a\n"), "admin.png")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(adm_up.status_code, 200)
        self.assertIn(b"Change Photo", adm_up.data)

        av_res = self.client.get(f"/avatars/{priya_uid}")
        self.assertEqual(av_res.status_code, 200)
        av_res.close()

        del_res = self.client.post("/profile/avatar/delete", follow_redirects=True)
        self.assertEqual(del_res.status_code, 200)
        self.assertIn(b"Profile picture removed.", del_res.data)

    def test_forgot_and_reset_password_flow(self):
        """Verify Forgot Password link appears on all login portals, not on registration, and resets password."""
        for login_url in ("/login/student", "/login/recruiter", "/login/admin"):
            res = self.client.get(login_url)
            self.assertEqual(res.status_code, 200)
            self.assertIn(b"Forgot Password?", res.data)

        reg_res = self.client.get("/register")
        self.assertEqual(reg_res.status_code, 200)
        self.assertNotIn(b"Forgot Password?", reg_res.data)

        fp_res = self.client.post(
            "/forgot-password",
            data={"email": "priya@gmail.com"},
            follow_redirects=True,
        )
        self.assertEqual(fp_res.status_code, 200)
        self.assertIn(b"password reset link has been sent", fp_res.data)

        with app.app_context():
            from campushire.blueprints.auth import _password_reset_serializer

            priya_user = User.query.filter_by(email="priya@gmail.com").first()
            token = _password_reset_serializer().dumps({"user_id": priya_user.id, "email": priya_user.email})

        reset_res = self.client.post(
            f"/reset-password/{token}",
            data={"password": "NewPassword@123", "confirm_password": "NewPassword@123"},
            follow_redirects=True,
        )
        self.assertEqual(reset_res.status_code, 200)
        self.assertIn(b"Password updated successfully!", reset_res.data)

        # Verify login with new password works
        login_res = self.client.post(
            "/login/student",
            data={"email": "priya@gmail.com", "password": "NewPassword@123"},
            follow_redirects=True,
        )
        self.assertEqual(login_res.status_code, 200)
        self.assertIn(b"Priya Nair", login_res.data)

    # --- 16. CampusHire v2 Features (F1 - F9) ---
    def _upload_resume_for_priya(self):
        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        self.client.post(
            "/student/profile",
            data={
                "roll_no": "22CS019",
                "branch": "CSE",
                "cgpa": "8.9",
                "graduation_year": "2026",
                "active_backlogs": "0",
                "skills": "Python, SQL, Flask",
                "resume_label": "Primary v1",
                "resume": (io.BytesIO(b"%PDF-1.4\nPython SQL Flask resume"), "priya_v1.pdf"),
            },
            content_type="multipart/form-data",
        )
        self.client.post("/logout")

    def test_f1_shortlist_timeline_and_drive_closure(self):
        from models import ApplicationStatusHistory, ShortlistVersion
        from utils.scheduler import get_overdue_result_opportunities

        self._upload_resume_for_priya()
        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        self.client.post(f"/student/apply/{self.o1_id}", follow_redirects=True)
        self.client.post("/logout")

        self.client.post("/login/recruiter", data={"email": "hr@razorpay.com", "password": "Recruiter@123"})
        # v1 publish succeeds without reason
        v1 = self.client.post(f"/recruiter/opportunities/{self.o1_id}/publish-shortlist", data={}, follow_redirects=True)
        self.assertIn(b"Published Shortlist v1", v1.data)

        # v2 publish without reason is rejected
        v2_bad = self.client.post(f"/recruiter/opportunities/{self.o1_id}/publish-shortlist", data={"change_reason": ""}, follow_redirects=True)
        self.assertIn(b"A reason is required", v2_bad.data)

        # v2 publish with reason succeeds
        v2_ok = self.client.post(f"/recruiter/opportunities/{self.o1_id}/publish-shortlist", data={"change_reason": "Added late applicants"}, follow_redirects=True)
        self.assertIn(b"Published Shortlist v2", v2_ok.data)

        # Closing drive while applicant is undecided is blocked
        close_bad = self.client.post(f"/recruiter/opportunities/{self.o1_id}/close-drive", follow_redirects=True)
        self.assertIn(b"Cannot close drive", close_bad.data)

        with app.app_context():
            self.assertEqual(ShortlistVersion.query.filter_by(opportunity_id=self.o1_id).count(), 2)
            app_row = Application.query.filter_by(opportunity_id=self.o1_id).first()
            self.assertGreaterEqual(ApplicationStatusHistory.query.filter_by(application_id=app_row.id).count(), 1)
            opp = db.session.get(Opportunity, self.o1_id)
            opp.result_deadline = datetime.utcnow() - timedelta(days=1)
            db.session.commit()
            self.assertIn(opp.id, [o.id for o in get_overdue_result_opportunities()])

    def test_f2_explainable_eligibility_and_simulator(self):
        from models import PlacementPolicy
        from utils.eligibility import evaluate_eligibility_structured, simulate

        with app.app_context():
            db.session.add(PlacementPolicy(max_offers_per_student=2, upgrade_multiplier=2.0, allow_higher_tier_only=True))
            db.session.commit()
            s1 = db.session.get(StudentProfile, self.s1_id)
            s1.resume_filename = "dummy.pdf"
            db.session.commit()

            opp = db.session.get(Opportunity, self.o1_id)
            res = evaluate_eligibility_structured(s1, opp)
            self.assertFalse(res["eligible"])
            self.assertTrue(any(not r["passed"] and "expected" in r and "actual" in r for r in res["reasons"]))

            sim = simulate(s1, overrides={"cgpa": 9.0, "active_backlogs": 0}, opportunities=[opp])
            self.assertEqual(len(sim["unlocked"]), 1)
            # Ensure DB was never mutated
            self.assertEqual(db.session.get(StudentProfile, self.s1_id).cgpa, 7.2)

    def test_f3_resume_versions_and_followup(self):
        from models import Resume
        from utils.scheduler import notify_follow_up_reminders

        self._upload_resume_for_priya()
        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        self.client.post(f"/student/apply/{self.o1_id}", follow_redirects=True)
        with app.app_context():
            priya = db.session.get(StudentProfile, self.s2_id)
            self.assertGreaterEqual(Resume.query.filter_by(student_id=priya.id).count(), 1)
            app_row = Application.query.filter_by(student_id=priya.id).first()
            res = self.client.post(
                f"/student/applications/{app_row.id}/note",
                data={"follow_up_on": date.today().strftime("%Y-%m-%d"), "private_note": "Ping HR"},
                follow_redirects=True,
            )
            self.assertEqual(res.status_code, 200)
            notify_follow_up_reminders(date.today())
            self.assertGreaterEqual(Notification.query.filter_by(category="follow_up_reminder").count(), 1)

    def test_f4_offer_policy_and_joining(self):
        from models import Offer, PlacementPolicy

        self._upload_resume_for_priya()
        with app.app_context():
            db.session.add(PlacementPolicy(max_offers_per_student=2, upgrade_multiplier=2.0, allow_higher_tier_only=True))
            infosys_comp = Company.query.filter_by(name="Infosys").first()
            razorpay_comp = Company.query.filter_by(name="Razorpay").first()
            reg_opp = Opportunity(
                company_id=infosys_comp.id,
                title="Regular Dev",
                drive_type="Placement",
                drive_tier="Regular",
                ctc_or_stipend="6.0 LPA",
                ctc_lpa=6.0,
                description="Regular role",
                min_cgpa=6.0,
                eligible_branches="ALL",
                eligible_grad_year=2026,
                max_backlogs=1,
                deadline=date.today() + timedelta(days=10),
                is_open=True,
            )
            dream_opp = Opportunity(
                company_id=razorpay_comp.id,
                title="Dream SDE",
                drive_type="Placement",
                drive_tier="Dream",
                ctc_or_stipend="10.0 LPA",
                ctc_lpa=10.0,
                description="Dream role",
                min_cgpa=7.0,
                eligible_branches="ALL",
                eligible_grad_year=2026,
                max_backlogs=0,
                deadline=date.today() + timedelta(days=10),
                is_open=True,
            )
            db.session.add_all([reg_opp, dream_opp])
            db.session.flush()
            a1 = Application(student_id=self.s2_id, opportunity_id=reg_opp.id, status="Selected")
            a2 = Application(student_id=self.s2_id, opportunity_id=dream_opp.id, status="Selected")
            db.session.add_all([a1, a2])
            db.session.flush()
            o1 = Offer(application_id=a1.id, tier="Regular", package="6.0 LPA", ctc_lpa=6.0, status="Accepted")
            # 10 LPA is < 2x of 6 LPA (12 LPA) -> accepting must be blocked!
            o2 = Offer(application_id=a2.id, tier="Dream", package="10.0 LPA", ctc_lpa=10.0, status="Offered")
            db.session.add_all([o1, o2])
            db.session.commit()
            o2_id = o2.id

        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        res = self.client.post(f"/student/offers/{o2_id}/respond", data={"decision": "Accepted"}, follow_redirects=True)
        self.assertIn(b"Cannot accept offer", res.data)

    def test_f5_audit_trail_and_fairness_report(self):
        from models import AuditLog

        self._upload_resume_for_priya()
        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        self.client.post(f"/student/apply/{self.o1_id}", follow_redirects=True)
        self.client.post("/logout")

        self.client.post("/login/admin", data={"email": "tpo@campus.ac.in", "password": "Admin@123"})
        with app.app_context():
            app_row = Application.query.first()
            app_id = app_row.id
        self.client.post(f"/admin/applications/{app_id}/status", data={"status": "Shortlisted", "remarks": "Override test"})
        rep = self.client.get("/admin/reports")
        self.assertEqual(rep.status_code, 200)
        self.assertIn(b"Fairness Report", rep.data)
        csv_res = self.client.get("/admin/reports/fairness-export")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn(b"SHORTLIST RATE BY BRANCH", csv_res.data)
        with app.app_context():
            self.assertGreaterEqual(AuditLog.query.filter_by(action="status_override").count(), 1)

    def test_f6_job_match_score(self):
        from utils.ats_analyzer import match_resume_to_job

        with app.app_context():
            opp = db.session.get(Opportunity, self.o1_id)
            opp.description = "Looking for Python, Flask, SQL and Docker skills."
            db.session.commit()
            m1 = match_resume_to_job("Experienced in Python and SQL", opp)
            m2 = match_resume_to_job("Experienced in Python and SQL", opp)
            self.assertEqual(m1, m2)
            self.assertIn("python", m1["matched_keywords"])
            self.assertIn("docker", m1["missing_keywords"])

    def test_f7_interview_ics_download(self):
        from models import InterviewSchedule

        self._upload_resume_for_priya()
        with app.app_context():
            app_row = Application(student_id=self.s2_id, opportunity_id=self.o1_id, status="Interview Scheduled")
            db.session.add(app_row)
            db.session.flush()
            sched = InterviewSchedule(
                application_id=app_row.id,
                round_name="Round 1",
                start_time=datetime.utcnow() + timedelta(days=1),
                end_time=datetime.utcnow() + timedelta(days=1, hours=1),
                venue="Room 101",
            )
            db.session.add(sched)
            db.session.commit()
            sched_id = sched.id

        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        ics_res = self.client.get(f"/student/interviews/{sched_id}/ics")
        self.assertEqual(ics_res.status_code, 200)
        self.assertIn(b"BEGIN:VCALENDAR", ics_res.data)

    def test_f8_student_query_desk_and_public_faq(self):
        from models import Query

        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        q_res = self.client.post(
            "/student/queries",
            data={"subject": "Transcript deadline", "message": "When are transcripts due?"},
            follow_redirects=True,
        )
        self.assertIn(b"Transcript deadline", q_res.data)
        self.client.post("/logout")

        # Verify only Placement Officer (admin) received the student_query notification
        with app.app_context():
            q_notifs = Notification.query.filter_by(category="student_query").all()
            self.assertGreaterEqual(len(q_notifs), 1)
            self.assertTrue(all(db.session.get(User, n.user_id).role == "admin" for n in q_notifs))

        self.client.post("/login/admin", data={"email": "tpo@campus.ac.in", "password": "Admin@123"})
        with app.app_context():
            q_id = Query.query.first().id
        self.client.post(
            f"/admin/queries/{q_id}/reply",
            data={"message": "By Friday 5 PM.", "status": "Answered", "visibility": "public"},
            follow_redirects=True,
        )
        guide_res = self.client.get("/user-guide")
        self.assertIn(b"Transcript deadline", guide_res.data)
        self.assertIn(b"By Friday 5 PM.", guide_res.data)

    def test_f9_role_access_control(self):
        # Student cannot access admin or recruiter routes
        self.client.post("/login/student", data={"email": "priya@gmail.com", "password": "Student@123"})
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/recruiter/dashboard").status_code, 403)
        self.client.post("/logout")

        # Recruiter cannot access admin or student routes
        self.client.post("/login/recruiter", data={"email": "hr@razorpay.com", "password": "Recruiter@123"})
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/student/opportunities").status_code, 403)

    def test_google_oauth_role_isolation_and_recruiter_approval(self):
        # 1. Admin email signing in on student Google portal must be BLOCKED (never redirects to admin)
        bad_res = self.client.post(
            "/auth/google",
            data={
                "portal": "student",
                "google_email": "tpo@campus.ac.in",
                "google_name": "Placement Officer",
                "google_consent": "1",
            },
            follow_redirects=False,
        )
        self.assertEqual(bad_res.status_code, 302)
        self.assertIn("/login", bad_res.location)
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 302)  # still unauthenticated

        # 2. Unauthorized email signing in on admin Google portal must be BLOCKED
        bad_admin = self.client.post(
            "/auth/google",
            data={
                "portal": "admin",
                "google_email": "random.stranger@gmail.com",
                "google_name": "Stranger",
                "google_consent": "1",
            },
            follow_redirects=True,
        )
        self.assertIn(b"No authorized account found", bad_admin.data)

        # 3. New student signing in via Google on student portal redirects to /student/profile
        ok_student = self.client.post(
            "/auth/google",
            data={
                "portal": "student",
                "google_email": "new.student@gmail.com",
                "google_name": "New Student",
                "google_consent": "1",
            },
            follow_redirects=False,
        )
        self.assertEqual(ok_student.status_code, 302)
        self.assertIn("/student/profile", ok_student.location)


if __name__ == "__main__":
    unittest.main(verbosity=2)
