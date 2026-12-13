from datetime import date, datetime, time
from typing import Dict, List, Optional, Set, Tuple

from models import Application, DriveSchedule, InterviewSchedule, Opportunity


def detect_student_interview_clashes(
    student_id: int,
    new_start: datetime,
    new_end: datetime,
    exclude_schedule_id: Optional[int] = None,
) -> List[InterviewSchedule]:
    """
    Return existing InterviewSchedule rows for this student whose interval
    [start_time, end_time] overlaps with [new_start, new_end].
    Two intervals [s1, e1) and [s2, e2) overlap iff s1 < e2 and e1 > s2.
    """
    query = (
        InterviewSchedule.query.join(Application, InterviewSchedule.application_id == Application.id)
        .filter(
            Application.student_id == student_id,
            InterviewSchedule.start_time < new_end,
            InterviewSchedule.end_time > new_start,
        )
    )
    if exclude_schedule_id is not None:
        query = query.filter(InterviewSchedule.id != exclude_schedule_id)
    return query.order_by(InterviewSchedule.start_time.asc()).all()


def get_student_interview_clash_map(student_id: int) -> Tuple[List[InterviewSchedule], Set[int], List[str]]:
    """
    Load all scheduled interviews for a student chronologically and detect
    any pairwise overlapping intervals. Returns (schedules, clashing_ids, warnings).
    """
    schedules = (
        InterviewSchedule.query.join(Application, InterviewSchedule.application_id == Application.id)
        .filter(Application.student_id == student_id)
        .order_by(InterviewSchedule.start_time.asc())
        .all()
    )
    clashing_ids: Set[int] = set()
    warnings: List[str] = []

    for i in range(len(schedules)):
        for j in range(i + 1, len(schedules)):
            s1, s2 = schedules[i], schedules[j]
            if s1.start_time < s2.end_time and s1.end_time > s2.start_time:
                clashing_ids.add(s1.id)
                clashing_ids.add(s2.id)
                c1 = s1.application.opportunity.company.name
                c2 = s2.application.opportunity.company.name
                warnings.append(
                    f"Time Clash on {s1.start_time.strftime('%Y-%m-%d')}: "
                    f"{c1} ({s1.start_time.strftime('%H:%M')}–{s1.end_time.strftime('%H:%M')}) overlaps with "
                    f"{c2} ({s2.start_time.strftime('%H:%M')}–{s2.end_time.strftime('%H:%M')})."
                )
    return schedules, clashing_ids, warnings


def _parse_branch_set(branches_str: str) -> Set[str]:
    tokens = {b.strip().upper() for b in (branches_str or "ALL").split(",") if b.strip()}
    return tokens or {"ALL"}


def _branches_overlap(b1: str, b2: str) -> bool:
    s1 = _parse_branch_set(b1)
    s2 = _parse_branch_set(b2)
    if "ALL" in s1 or "ALL" in s2:
        return True
    return bool(s1 & s2)


def detect_drive_schedule_conflicts(
    event_date: date,
    start_time: time,
    end_time: time,
    venue: str,
    opportunity: Opportunity,
    exclude_schedule_id: Optional[int] = None,
) -> Dict:
    """
    Smart Drive Conflict & Venue Allocation Checker:
    1. Hard Venue Conflict: Same venue booked at overlapping time on the same date.
    2. Branch Pool Overlap Warning: Different drive targeting overlapping branches & grad year at the same time.
    """
    same_day = DriveSchedule.query.filter(
        DriveSchedule.event_date == event_date,
        DriveSchedule.start_time < end_time,
        DriveSchedule.end_time > start_time,
    )
    if exclude_schedule_id is not None:
        same_day = same_day.filter(DriveSchedule.id != exclude_schedule_id)

    overlapping = same_day.all()
    venue_norm = (venue or "").strip().lower()

    venue_conflicts = []
    branch_warnings = []

    for existing in overlapping:
        if (existing.venue or "").strip().lower() == venue_norm:
            venue_conflicts.append(
                f"Venue '{existing.venue}' is already booked by {existing.opportunity.company.name} "
                f"({existing.round_type}) from {existing.start_time.strftime('%H:%M')} to {existing.end_time.strftime('%H:%M')}."
            )
        elif (
            existing.opportunity_id != opportunity.id
            and existing.opportunity.eligible_grad_year == opportunity.eligible_grad_year
            and _branches_overlap(existing.opportunity.eligible_branches, opportunity.eligible_branches)
        ):
            branch_warnings.append(
                f"Student Pool Overlap: {existing.opportunity.company.name} ({existing.round_type}, "
                f"Branches: {existing.opportunity.eligible_branches}) is also scheduled at "
                f"{existing.start_time.strftime('%H:%M')}–{existing.end_time.strftime('%H:%M')} in {existing.venue}."
            )

    return {
        "has_venue_conflict": bool(venue_conflicts),
        "venue_conflicts": venue_conflicts,
        "branch_warnings": branch_warnings,
    }


def generate_interview_ics(
    title: str,
    company_name: str,
    round_name: str,
    start_time,
    end_time,
    venue: str,
    description: str = "",
) -> str:
    """Generate a valid RFC-5545 .ics calendar event string for an interview."""
    import uuid
    from datetime import timezone

    uid = f"{uuid.uuid4()}@campushire.local"
    dtstamp = start_time.strftime("%Y%m%dT%H%M%SZ")
    dtstart = start_time.strftime("%Y%m%dT%H%M%S")
    dtend = end_time.strftime("%Y%m%dT%H%M%S")
    summary = f"{company_name} - {round_name} ({title})"
    desc = description or f"CampusHire Interview: {round_name} for {title} at {company_name}."

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//CampusHire//Interview Scheduler//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:REQUEST",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{dtstamp}",
        f"DTSTART:{dtstart}",
        f"DTEND:{dtend}",
        f"SUMMARY:{summary}",
        f"LOCATION:{venue}",
        f"DESCRIPTION:{desc}",
        "STATUS:CONFIRMED",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"


def get_overdue_result_opportunities(now: Optional[datetime] = None) -> List[Opportunity]:
    """Return open/unclosed opportunities whose result_deadline has passed with undecided applicants."""
    ref = now or datetime.utcnow()
    # Normalize naive vs aware comparison safely
    ref_naive = ref.replace(tzinfo=None) if getattr(ref, "tzinfo", None) else ref
    candidates = Opportunity.query.filter(
        Opportunity.result_deadline.isnot(None),
        Opportunity.drive_closed_at.is_(None),
    ).all()

    overdue: List[Opportunity] = []
    final_statuses = {"Selected", "Rejected", "Withdrawn"}
    for opp in candidates:
        dl = opp.result_deadline
        dl_naive = dl.replace(tzinfo=None) if getattr(dl, "tzinfo", None) else dl
        if dl_naive < ref_naive:
            has_open = any(a.status not in final_statuses for a in opp.applications)
            if has_open:
                overdue.append(opp)
    return overdue


def notify_overdue_result_deadlines(now: Optional[datetime] = None) -> int:
    """Create 'overdue results' notifications for admins and recruiters if not already sent today."""
    from campushire.extensions import db
    from campushire.models import Notification, RecruiterProfile, User
    from campushire.services.notification_service import create_notification

    overdue_opps = get_overdue_result_opportunities(now=now)
    if not overdue_opps:
        return 0

    admins = User.query.filter_by(role="admin").all()
    created = 0
    for opp in overdue_opps:
        title = f"Overdue Results: {opp.company.name} — {opp.title}"
        message = (
            f"Result deadline ({opp.result_deadline.strftime('%Y-%m-%d %H:%M')}) has passed "
            f"with undecided applicants."
        )
        for admin in admins:
            exists = Notification.query.filter_by(
                user_id=admin.id, category="overdue_results", title=title[:140]
            ).first()
            if not exists:
                create_notification(
                    user_id=admin.id,
                    category="overdue_results",
                    title=title,
                    message=message,
                    action_url=f"/admin/opportunities/{opp.id}/applicants",
                )
                created += 1

        recruiters = RecruiterProfile.query.filter_by(company_id=opp.company_id).all()
        for rec in recruiters:
            exists = Notification.query.filter_by(
                user_id=rec.user_id, category="overdue_results", title=title[:140]
            ).first()
            if not exists:
                create_notification(
                    user_id=rec.user_id,
                    category="overdue_results",
                    title=title,
                    message=message,
                    action_url=f"/recruiter/opportunities/{opp.id}/applicants",
                )
                created += 1

    if created:
        db.session.commit()
    return created


def notify_follow_up_reminders(today_date: Optional[date] = None) -> int:
    """Send in-app reminders for applications whose follow_up_on is today."""
    from campushire.extensions import db
    from campushire.models import Notification
    from campushire.services.notification_service import create_notification

    target_day = today_date or date.today()
    due_apps = Application.query.filter(Application.follow_up_on == target_day).all()
    created = 0
    for app_item in due_apps:
        title = f"Follow-up Reminder: {app_item.opportunity.company.name}"
        exists = Notification.query.filter_by(
            user_id=app_item.student.user_id,
            category="follow_up_reminder",
            title=title[:140],
        ).first()
        if not exists:
            note_snip = f" Note: {app_item.private_note[:100]}" if app_item.private_note else ""
            create_notification(
                user_id=app_item.student.user_id,
                category="follow_up_reminder",
                title=title,
                message=f"Follow up on your '{app_item.opportunity.title}' application today.{note_snip}",
                action_url="/student/applications",
            )
            created += 1
    if created:
        db.session.commit()
    return created
