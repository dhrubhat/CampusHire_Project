import csv
import io
from statistics import median
from typing import Dict, List, Tuple
from sqlalchemy import func
from campushire.extensions import db
from campushire.models import Application, Opportunity, StudentProfile
from utils.policy import get_effective_ctc_lpa, get_effective_tier


def build_branch_report() -> List[Dict]:
    """Aggregate placement metrics grouped by student branch."""
    branches = [r[0] for r in db.session.query(StudentProfile.branch).distinct().order_by(StudentProfile.branch).all()]
    rows = []
    for branch in branches:
        total_students = StudentProfile.query.filter_by(branch=branch).count()
        applied = (
            db.session.query(func.count(func.distinct(Application.student_id)))
            .join(StudentProfile, Application.student_id == StudentProfile.id)
            .filter(StudentProfile.branch == branch)
            .scalar()
        ) or 0
        shortlisted = (
            db.session.query(func.count(func.distinct(Application.student_id)))
            .join(StudentProfile, Application.student_id == StudentProfile.id)
            .filter(
                StudentProfile.branch == branch,
                Application.status.in_(["Shortlisted", "Interview Scheduled"]),
            )
            .scalar()
        ) or 0
        selected = (
            db.session.query(func.count(func.distinct(Application.student_id)))
            .join(StudentProfile, Application.student_id == StudentProfile.id)
            .filter(StudentProfile.branch == branch, Application.status == "Selected")
            .scalar()
        ) or 0
        pct = round((selected / total_students) * 100, 1) if total_students else 0.0
        rows.append({
            "branch": branch,
            "total_students": total_students,
            "applied": applied,
            "shortlisted": shortlisted,
            "selected": selected,
            "placement_pct": pct,
        })
    return rows


def build_naac_report_data() -> Tuple[List[Dict], Dict]:
    """Build NAAC Criterion 5.2 / NIRF compliant placement register & CTC stats."""
    selected_apps = (
        Application.query.filter_by(status="Selected")
        .join(StudentProfile, Application.student_id == StudentProfile.id)
        .join(Opportunity, Application.opportunity_id == Opportunity.id)
        .order_by(StudentProfile.graduation_year.desc(), StudentProfile.branch.asc(), StudentProfile.roll_no.asc())
        .all()
    )

    rows = []
    lpa_values = []
    unique_students = set()
    for idx, app_item in enumerate(selected_apps, start=1):
        st = app_item.student
        opp = app_item.opportunity
        unique_students.add(st.id)
        ctc_val = get_effective_ctc_lpa(opp)
        if opp.drive_type == "Placement" and ctc_val > 0:
            lpa_values.append(ctc_val)

        rows.append({
            "sl_no": idx,
            "grad_year": st.graduation_year,
            "roll_no": st.roll_no,
            "student_name": st.user.full_name,
            "branch": st.branch,
            "company_name": opp.company.name,
            "role_title": opp.title,
            "drive_type": opp.drive_type,
            "drive_tier": get_effective_tier(opp),
            "package": opp.ctc_or_stipend,
            "ctc_lpa": ctc_val,
            "offer_date": (app_item.updated_at or app_item.applied_at).strftime("%Y-%m-%d"),
            "remarks": app_item.remarks or "Verified",
        })

    summary = {
        "total_offers": len(rows),
        "unique_placed": len(unique_students),
        "highest_ctc": round(max(lpa_values), 2) if lpa_values else 0.0,
        "avg_ctc": round(sum(lpa_values) / len(lpa_values), 2) if lpa_values else 0.0,
        "median_ctc": round(median(lpa_values), 2) if lpa_values else 0.0,
    }
    return rows, summary


def generate_branch_summary_csv() -> str:
    """Generate CSV string for placement summary report."""
    branch_rows = build_branch_report()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Branch", "Total Students", "Applied", "Shortlisted/Interviewing", "Selected", "Selection %"])
    for row in branch_rows:
        writer.writerow([
            row["branch"],
            row["total_students"],
            row["applied"],
            row["shortlisted"],
            row["selected"],
            f"{row['placement_pct']}%",
        ])
    return output.getvalue()


def generate_naac_report_csv() -> str:
    """Generate CSV string for NAAC/NIRF placement report."""
    naac_rows, naac_summary = build_naac_report_data()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Sl. No.",
        "Graduation Year",
        "Roll Number",
        "Name of Student Placed",
        "Program / Branch",
        "Name of Employer",
        "Role / Designation",
        "Drive Type",
        "Drive Tier",
        "Pay Package / Stipend",
        "Package (LPA)",
        "Offer Date",
        "Remarks",
    ])
    for r in naac_rows:
        writer.writerow([
            r["sl_no"],
            r["grad_year"],
            r["roll_no"],
            r["student_name"],
            r["branch"],
            r["company_name"],
            r["role_title"],
            r["drive_type"],
            r["drive_tier"],
            r["package"],
            f"{r['ctc_lpa']:.2f}" if r["ctc_lpa"] > 0 else "N/A",
            r["offer_date"],
            r["remarks"],
        ])
    writer.writerow([])
    writer.writerow(["SUMMARY METRICS"])
    writer.writerow(["Total Offers Issued", naac_summary["total_offers"]])
    writer.writerow(["Unique Students Placed", naac_summary["unique_placed"]])
    writer.writerow(["Highest Package (LPA)", naac_summary["highest_ctc"]])
    writer.writerow(["Average Package (LPA)", naac_summary["avg_ctc"]])
    writer.writerow(["Median Package (LPA)", naac_summary["median_ctc"]])
    return output.getvalue()
