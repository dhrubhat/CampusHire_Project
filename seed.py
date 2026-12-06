import os
from datetime import date, datetime, time, timedelta

from app import app
from models import (
    Application,
    Company,
    DriveSchedule,
    InterviewSchedule,
    Notification,
    Opportunity,
    RecruiterProfile,
    StudentProfile,
    User,
    db,
    utcnow,
)
from utils.ats_analyzer import analyze_resume_ats, serialize_ats_report
from utils.policy import infer_drive_tier, parse_ctc_lpa


def _create_readable_pdf(upload_dir: str, filename: str, lines: list[str]) -> str:
    """Create a valid PDF file with a readable text content stream so ATS parsing works."""
    os.makedirs(upload_dir, exist_ok=True)
    escaped_lines = []
    y = 740
    for line in lines:
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        escaped_lines.append(f"BT /F1 10 Tf 48 {y} Td ({safe}) Tj ET")
        y -= 16
        if y < 48:
            break

    stream_body = "\n".join(escaped_lines).encode("latin-1", errors="ignore")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream_body)} >>\nstream\n".encode("ascii") + stream_body + b"\nendstream endobj\n",
    ]

    pdf_bytes = b"%PDF-1.4\n"
    offsets = []
    for obj in objects:
        offsets.append(len(pdf_bytes))
        pdf_bytes += obj
    xref_pos = len(pdf_bytes)
    pdf_bytes += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii")
    for off in offsets:
        pdf_bytes += f"{off:010d} 00000 n \n".encode("ascii")
    pdf_bytes += f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")

    dest_path = os.path.join(upload_dir, filename)
    with open(dest_path, "wb") as f:
        f.write(pdf_bytes)
    return dest_path


def seed_database():
    with app.app_context():
        db.drop_all()
        db.create_all()

        # 1. Placement-Cell Admin (Placement Officer)
        admin = User(
            full_name="Dr. Shrikant M.",
            email="tpo@campus.ac.in",
            role="admin",
        )
        admin.set_password("Admin@123")
        db.session.add(admin)
        db.session.flush()

        # 2. 6 Companies matching the 6 student resume targets
        companies_data = [
            ("Microsoft", "Cloud & Enterprise Software", "Bengaluru", "https://microsoft.com"),
            ("Flipkart", "E-Commerce & Design", "Bengaluru", "https://flipkart.com"),
            ("Accenture Cybersecurity", "Cybersecurity & Consulting", "Pune", "https://accenture.com"),
            ("Deloitte", "Consulting & Analytics", "Hyderabad", "https://deloitte.com"),
            ("Google", "AI, Search & Cloud", "Hyderabad", "https://google.com"),
            ("Amazon", "Cloud & E-Commerce", "Bengaluru", "https://amazon.jobs"),
        ]
        companies = {}
        for name, industry, location, website in companies_data:
            c = Company(name=name, industry=industry, location=location, website=website)
            db.session.add(c)
            db.session.flush()
            companies[name] = c

        # 3. 6 Students from the attached resume PDFs
        students_data = [
            {
                "name": "Karthik Rao",
                "email": "karthik.rao@example.com",
                "password": "Karthik@123",
                "roll_no": "22CS101",
                "branch": "CSE",
                "cgpa": 8.8,
                "grad_year": 2026,
                "backlogs": 0,
                "target_company": "Microsoft",
                "skills": "Product Strategy, Roadmapping, A/B Testing, SQL, Jira, Python, Mixpanel, User Interviews, Agile and Scrum",
                "verified": True,
                "resume_lines": [
                    "Karthik Rao",
                    "Associate Product Manager Intern (target: Microsoft)",
                    "Mumbai, Maharashtra | karthik.rao@example.com | +91 98200 55180",
                    "SUMMARY",
                    "B.Tech Computer Science student who has led three student-built products from idea to launch.",
                    "EDUCATION",
                    "B.Tech, Computer Science, Mumbai Institute of Technology, 2022 to 2026. CGPA 8.8/10",
                    "SKILLS",
                    "Product Strategy, Roadmapping, A/B Testing, SQL, Jira, Python, Mixpanel, User Interviews, Agile and Scrum",
                    "PROJECTS",
                    "Campus Event App: Led a team of five to launch an event discovery app used by 1,800 students, growing weekly active users by 35 percent.",
                    "Study Group Matcher: Defined MVP, ran A/B tests, improved session completion rate from 18 to 31 percent.",
                    "EXPERIENCE",
                    "Product Intern, Brightpath EdTech, Mumbai (January to April 2025) - Wrote user stories for 5,000 monthly learners; analyzed SQL funnel data.",
                ],
            },
            {
                "name": "Sneha Iyer",
                "email": "sneha.iyer@example.com",
                "password": "Sneha@123",
                "roll_no": "22DS102",
                "branch": "BDes",
                "cgpa": 8.7,
                "grad_year": 2026,
                "backlogs": 0,
                "target_company": "Flipkart",
                "skills": "Figma, Adobe XD, user interviews, usability testing, wireframing, design systems, HTML and CSS basics, Maze, Miro",
                "verified": True,
                "resume_lines": [
                    "Sneha Iyer",
                    "UI and UX Design Intern (target: Flipkart)",
                    "Chennai, Tamil Nadu | sneha.iyer@example.com | +91 99400 27734",
                    "SUMMARY",
                    "B.Des (Interaction Design) student with a portfolio of mobile and web interfaces for e-commerce and health apps.",
                    "EDUCATION",
                    "B.Des, Interaction Design, Chennai School of Design, 2022 to 2026. CGPA 8.7/10",
                    "SKILLS",
                    "Figma, Adobe XD, user interviews, usability testing, wireframing, design systems, HTML and CSS basics, Maze, Miro",
                    "PROJECTS",
                    "Grocery Checkout Redesign: Ran 12 user interviews and redesigned checkout flow, cutting drop-off by 25 percent.",
                    "Accessibility Audit of a Health App: Audited against WCAG 2.1 and delivered prioritized fix list.",
                    "EXPERIENCE",
                    "UX Design Intern, Pixelcraft Studio, Chennai (May to July 2025) - Designed onboarding screens for 10,000 users; maintained 60 Figma components.",
                ],
            },
            {
                "name": "Arjun Reddy",
                "email": "arjun.reddy@example.com",
                "password": "Arjun@123",
                "roll_no": "20IT103",
                "branch": "IT",
                "cgpa": 8.2,
                "grad_year": 2024,
                "backlogs": 0,
                "target_company": "Accenture Cybersecurity",
                "skills": "Network Security, Wireshark, Nmap, Burp Suite, Splunk, Linux administration, Python scripting, OWASP Top 10, Incident Response",
                "verified": True,
                "resume_lines": [
                    "Arjun Reddy",
                    "Security Operations Analyst (target: Accenture Cybersecurity)",
                    "Pune, Maharashtra | arjun.reddy@example.com | +91 98230 66017",
                    "SUMMARY",
                    "B.E. Information Technology graduate with practical experience in network security, vulnerability assessment, and SIEM monitoring.",
                    "EDUCATION",
                    "B.E., Information Technology, Pune Institute of Engineering, 2020 to 2024. Score 8.2/10",
                    "SKILLS",
                    "Network Security, Wireshark, Nmap, Burp Suite, Splunk, Linux administration, Python scripting, OWASP Top 10, Incident Response",
                    "PROJECTS",
                    "Home SOC Lab: Built monitoring stack with Splunk and Sysmon, detecting simulated phishing and brute-force attacks in under 10 minutes.",
                    "Web Vulnerability Assessment: Identified 14 issues including SQL injection and stored XSS.",
                    "EXPERIENCE",
                    "IT Support Intern, Sahyadri Hospital Group, Pune (June to August 2023) - Resolved 120 helpdesk tickets with audit logging.",
                ],
            },
            {
                "name": "Priya Nair",
                "email": "priya.nair@example.com",
                "password": "Priya@123",
                "roll_no": "24BA104",
                "branch": "BCom",
                "cgpa": 8.6,
                "grad_year": 2026,
                "backlogs": 0,
                "target_company": "Deloitte",
                "skills": "SQL, Excel, Power BI, Tableau, Python (pandas), Financial Modelling, Stakeholder Communication",
                "verified": False,
                "resume_lines": [
                    "Priya Nair",
                    "Analyst, Data and Analytics (target: Deloitte)",
                    "Kochi, Kerala | priya.nair@example.com | +91 94470 33390",
                    "SUMMARY",
                    "B.Com (Honours) graduate with a minor in Data Science and strong skills in SQL, Excel, and Power BI.",
                    "EDUCATION",
                    "B.Com (Honours), Kerala Commerce College, 2021 to 2024. Score 8.6/10; PGDM Business Analytics 2024 to 2026",
                    "SKILLS",
                    "SQL, Excel (pivot tables, VBA basics), Power BI, Tableau, Python (pandas), Financial Modelling, Stakeholder Communication",
                    "PROJECTS",
                    "Sales Performance Dashboard: Built Power BI dashboard tracking 12 KPIs across 8 regions.",
                    "Customer Churn Analysis: Used Python and logistic regression to identify churn drivers.",
                    "EXPERIENCE",
                    "Finance Intern, Malabar Textiles Pvt Ltd, Kochi (January to March 2024) - Automated monthly reconciliation saving 15 hours per month.",
                ],
            },
            {
                "name": "Rohan Mehta",
                "email": "rohan.mehta@example.com",
                "password": "Rohan@123",
                "roll_no": "22CS105",
                "branch": "CSE",
                "cgpa": 9.1,
                "grad_year": 2026,
                "backlogs": 0,
                "target_company": "Google",
                "skills": "Python, C++, TensorFlow, PyTorch, scikit-learn, SQL, BigQuery, Apache Beam, Kubernetes basics, Linear Algebra, Statistics",
                "verified": True,
                "resume_lines": [
                    "Rohan Mehta",
                    "Software Engineer, Machine Learning (target: Google)",
                    "Hyderabad, Telangana | rohan.mehta@example.com | +91 90000 47812",
                    "SUMMARY",
                    "B.Tech Computer Science student specializing in machine learning and natural language processing.",
                    "EDUCATION",
                    "B.Tech, Computer Science, Hyderabad Institute of Engineering, 2022 to 2026. CGPA 9.1/10",
                    "SKILLS",
                    "Python, C++, TensorFlow, PyTorch, scikit-learn, SQL, BigQuery, Apache Beam, Kubernetes basics, Linear Algebra, Statistics",
                    "PROJECTS",
                    "Multilingual Sentiment Model: Fine-tuned transformer model reaching 88 percent F1 on held-out test set.",
                    "Distributed Feature Pipeline: Built Apache Beam pipeline processing 5 million records daily on Google Cloud Dataflow.",
                    "EXPERIENCE",
                    "ML Research Intern, Deccan AI Lab, Hyderabad (June to August 2025) - Reduced model training time by 30 percent.",
                ],
            },
            {
                "name": "Ananya Krishnan",
                "email": "ananya.krishnan@example.com",
                "password": "Ananya@123",
                "roll_no": "23CS106",
                "branch": "CSE",
                "cgpa": 8.9,
                "grad_year": 2027,
                "backlogs": 0,
                "target_company": "Amazon",
                "skills": "Java, Python, C++, Spring Boot, PostgreSQL, AWS (EC2, S3, Lambda), Docker, Git, Data Structures and Algorithms",
                "verified": False,
                "resume_lines": [
                    "Ananya Krishnan",
                    "Backend SDE Intern (target: Amazon)",
                    "Bengaluru, Karnataka | ananya.krishnan@example.com | +91 98450 11223",
                    "SUMMARY",
                    "Final-year B.Tech Computer Science student with hands-on experience building scalable REST APIs in Java and Spring Boot.",
                    "EDUCATION",
                    "B.Tech, Computer Science and Engineering, Bengaluru Institute of Technology, 2023 to 2027. CGPA 8.9/10",
                    "SKILLS",
                    "Java, Python, C++, Spring Boot, PostgreSQL, AWS (EC2, S3, Lambda), Docker, Git, Data Structures and Algorithms",
                    "PROJECTS",
                    "Order Tracking Microservice: Built Spring Boot service tested at 2,000 requests per minute, cutting latency by 40 percent.",
                    "Campus Ride Sharing API: Designed REST endpoints and JWT authentication for 300 users deployed on AWS EC2.",
                    "EXPERIENCE",
                    "Software Engineering Intern, Zenvora Tech Pvt Ltd, Bengaluru (May to July 2025) - Raised module test coverage from 55 to 82 percent.",
                ],
            },
        ]

        student_profiles = []
        upload_dir = app.config["UPLOAD_FOLDER"]
        for s in students_data:
            user = User(full_name=s["name"], email=s["email"], role="student")
            user.set_password(s["password"])
            db.session.add(user)
            db.session.flush()

            resume_name = f"student_{s['roll_no'].lower()}_resume.pdf"
            pdf_path = _create_readable_pdf(upload_dir, resume_name, s["resume_lines"])
            target_comp = companies[s["target_company"]]
            ats_rep = analyze_resume_ats(
                pdf_path,
                declared_skills=s["skills"],
                target_keywords=[target_comp.name],
            )

            profile = StudentProfile(
                user_id=user.id,
                roll_no=s["roll_no"],
                branch=s["branch"],
                cgpa=s["cgpa"],
                graduation_year=s["grad_year"],
                active_backlogs=s["backlogs"],
                skills=s["skills"],
                target_company_id=target_comp.id,
                resume_filename=resume_name,
                resume_verification_status="Verified" if s["verified"] else "Pending",
                resume_verified_by="Dr. Shrikant M. (Placement Cell)" if s["verified"] else None,
                ats_score=ats_rep["score"],
                ats_status=ats_rep["status"],
                ats_feedback=serialize_ats_report(ats_rep),
                ats_checked_at=utcnow(),
            )
            db.session.add(profile)
            student_profiles.append(profile)

        db.session.flush()

        # 4. Recruiters for the companies
        recruiters_data = [
            ("Vikram Joshi", "talent@microsoft.com", "Microsoft", "University Recruiting Lead"),
            ("Neha Kapoor", "design.hiring@flipkart.com", "Flipkart", "Design Talent Partner"),
            ("Siddharth Nair", "security.hr@accenture.com", "Accenture Cybersecurity", "Cybersecurity Recruiter"),
            ("Kavya Menon", "campus@deloitte.com", "Deloitte", "Campus Analytics Recruiter"),
            ("Aditi Verma", "ml.hiring@google.com", "Google", "Technical Recruiter"),
            ("Rahul Deshmukh", "sde.interns@amazon.com", "Amazon", "SDE Campus Recruiter"),
        ]
        recruiter_users = {}
        for name, email, comp_name, designation in recruiters_data:
            r_user = User(full_name=name, email=email, role="recruiter")
            r_user.set_password("Recruiter@123")
            db.session.add(r_user)
            db.session.flush()
            db.session.add(
                RecruiterProfile(
                    user_id=r_user.id,
                    company_id=companies[comp_name].id,
                    designation=designation,
                )
            )
            recruiter_users[comp_name] = r_user

        # 5. 6 Opportunities matching the students' target roles & companies
        today = date.today()
        opps_data = [
            ("Microsoft", "Associate Product Manager Intern", "Internship", "55,000 / month",
             "Work with product managers and engineering teams on roadmapping, A/B testing, and SQL funnel analytics.", 7.5, "CSE, IT", 2026, 0, today + timedelta(days=18), True),
            ("Flipkart", "UI and UX Design Intern", "Internship", "40,000 / month",
             "Design user-centered e-commerce flows, conduct usability testing, and contribute to Figma design systems.", 7.5, "BDes, CSE, Other", 2026, 0, today + timedelta(days=20), True),
            ("Accenture Cybersecurity", "Security Operations Analyst", "Placement", "9.0 LPA",
             "Monitor SIEM alerts in Splunk, perform vulnerability assessments, and respond to security incidents.", 7.0, "CSE, IT, ECE", 2024, 0, today + timedelta(days=22), True),
            ("Deloitte", "Analyst, Data and Analytics", "Placement", "10.5 LPA",
             "Build Power BI & Tableau dashboards, financial models, and predictive analytics solutions for clients.", 7.5, "BCom, BBA, MBA, CSE, IT", 2026, 0, today + timedelta(days=25), True),
            ("Google", "Software Engineer, Machine Learning", "Placement", "24.0 LPA",
             "Design and deploy scalable NLP and ML pipelines using TensorFlow, PyTorch, and distributed data systems.", 8.5, "CSE, IT", 2026, 0, today + timedelta(days=15), True),
            ("Amazon", "Backend SDE Intern", "Internship", "60,000 / month",
             "Build high-throughput Java/Spring Boot microservices on AWS with automated unit and integration testing.", 8.0, "CSE, IT", 2027, 0, today + timedelta(days=21), True),
        ]

        opportunities = []
        for comp_name, title, drive_type, ctc, desc, min_cgpa, branches, grad_year, max_bl, deadline, is_open in opps_data:
            ctc_lpa = parse_ctc_lpa(ctc)
            tier = infer_drive_tier(drive_type, ctc_lpa)
            opp = Opportunity(
                company_id=companies[comp_name].id,
                title=title,
                drive_type=drive_type,
                drive_tier=tier,
                ctc_or_stipend=ctc,
                ctc_lpa=ctc_lpa,
                description=desc,
                min_cgpa=min_cgpa,
                eligible_branches=branches,
                eligible_grad_year=grad_year,
                max_backlogs=max_bl,
                deadline=deadline,
                is_open=is_open,
            )
            db.session.add(opp)
            opportunities.append(opp)

        db.session.flush()

        # 6. Initial Applications matching each student with their target company
        apps = [
            Application(student_id=student_profiles[0].id, opportunity_id=opportunities[0].id, status="Shortlisted", remarks="Strong product case study & ATS Friendly"),
            Application(student_id=student_profiles[1].id, opportunity_id=opportunities[1].id, status="Interview Scheduled", remarks="Portfolio & Figma review scheduled"),
            Application(student_id=student_profiles[2].id, opportunity_id=opportunities[2].id, status="Applied", remarks="SOC lab & CompTIA Security+ reviewed"),
            Application(student_id=student_profiles[3].id, opportunity_id=opportunities[3].id, status="Applied", remarks="Pending recruiter ATS verification"),
            Application(student_id=student_profiles[4].id, opportunity_id=opportunities[4].id, status="Selected", remarks="ML Research & NLP offer extended (24.0 LPA)"),
            Application(student_id=student_profiles[5].id, opportunity_id=opportunities[5].id, status="Shortlisted", remarks="Spring Boot & AWS project shortlisted"),
        ]
        db.session.add_all(apps)
        db.session.flush()

        # 7. Sample InterviewSchedule for Sneha Iyer (Flipkart)
        tomorrow = today + timedelta(days=1)
        db.session.add(
            InterviewSchedule(
                application_id=apps[1].id,
                round_name="Design Portfolio Review",
                start_time=datetime.combine(tomorrow, time(11, 0)),
                end_time=datetime.combine(tomorrow, time(12, 0)),
                venue="Seminar Hall A",
                notes="Present Figma design system & checkout redesign",
            )
        )

        # 8. Sample DriveSchedules
        db.session.add_all([
            DriveSchedule(
                opportunity_id=opportunities[0].id,
                event_date=today + timedelta(days=1),
                start_time=time(9, 30),
                end_time=time(12, 0),
                venue="Seminar Hall A",
                round_type="Technical Interview",
            ),
            DriveSchedule(
                opportunity_id=opportunities[1].id,
                event_date=today + timedelta(days=2),
                start_time=time(14, 0),
                end_time=time(16, 0),
                venue="Design Studio 102",
                round_type="Group Discussion",
            ),
            DriveSchedule(
                opportunity_id=opportunities[4].id,
                event_date=today + timedelta(days=4),
                start_time=time(10, 0),
                end_time=time(11, 30),
                venue="Main Auditorium",
                round_type="Pre-Placement Talk",
            ),
        ])

        # 9. Initial Notifications
        db.session.add_all([
            Notification(
                user_id=admin.id,
                category="resume_uploaded",
                title="Resume Pending Review: 24BA104",
                message="Priya Nair uploaded a resume (ATS Friendly). Pending final verification.",
                action_url="/admin/dashboard",
            ),
            Notification(
                user_id=recruiter_users["Microsoft"].id,
                category="new_application",
                title="New Applicant: Karthik Rao (22CS101)",
                message="Applied to Associate Product Manager Intern (CGPA 8.80, ATS Friendly).",
                action_url=f"/recruiter/opportunities/{opportunities[0].id}/applicants",
            ),
            Notification(
                user_id=recruiter_users["Deloitte"].id,
                category="resume_uploaded",
                title="ATS Resume Ready: Priya Nair (24BA104)",
                message="Priya Nair applied to Analyst, Data and Analytics. Review ATS scorecard & verify.",
                action_url=f"/recruiter/opportunities/{opportunities[3].id}/applicants",
            ),
        ])

        db.session.commit()

        print("Database seeded successfully with 6 resume students & matching companies!")
        for s in students_data:
            print(f"  Student: {s['name']} | {s['email']} / {s['password']} -> Target: {s['target_company']}")
        print("  Officer Login: tpo@campus.ac.in / Admin@123")
        print("  Recruiter Pass: Recruiter@123 (e.g. talent@microsoft.com, design.hiring@flipkart.com)")


if __name__ == "__main__":
    seed_database()
