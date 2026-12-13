import re
from typing import Dict, Tuple

from types import SimpleNamespace
from models import Application, Offer, Opportunity, PlacementPolicy


def get_active_policy():
    """Return the active PlacementPolicy row from DB or a default fallback."""
    try:
        policy = PlacementPolicy.query.first()
        if policy:
            return policy
    except Exception:
        pass
    return SimpleNamespace(
        max_offers_per_student=2,
        upgrade_multiplier=2.0,
        allow_higher_tier_only=True,
        default_min_cgpa=0.0,
        default_max_backlogs=0,
    )


TIER_ORDER = {
    "Internship": 0,
    "Regular": 1,
    "Dream": 2,
    "Super-Dream": 3,
}


def parse_ctc_lpa(ctc_str: str) -> float:
    """Extract numeric LPA package value from strings like '18.0 LPA' or '7.5 lpa'."""
    if not ctc_str:
        return 0.0
    match = re.search(r"(\d+(?:\.\d+)?)\s*lpa", ctc_str, re.IGNORECASE)
    if match:
        try:
            return float(match.group(1))
        except ValueError:
            return 0.0
    return 0.0


def infer_drive_tier(drive_type: str, ctc_lpa: float, explicit_tier: str = "") -> str:
    """Determine drive tier cleanly for internships and placement offers."""
    if drive_type == "Internship":
        return "Internship"
    if explicit_tier in {"Regular", "Dream", "Super-Dream"}:
        return explicit_tier
    if ctc_lpa >= 15.0:
        return "Super-Dream"
    if ctc_lpa >= 10.0:
        return "Dream"
    return "Regular"


def get_effective_ctc_lpa(opportunity: Opportunity) -> float:
    """Return explicit ctc_lpa or parse from ctc_or_stipend string."""
    val = getattr(opportunity, "ctc_lpa", 0.0) or 0.0
    if val > 0:
        return float(val)
    return parse_ctc_lpa(getattr(opportunity, "ctc_or_stipend", ""))


def get_effective_tier(opportunity: Opportunity) -> str:
    """Return effective tier for an opportunity."""
    ctc = get_effective_ctc_lpa(opportunity)
    explicit = getattr(opportunity, "drive_tier", "") or ""
    if opportunity.drive_type == "Internship":
        return "Internship"
    if explicit in {"Dream", "Super-Dream"}:
        return explicit
    return infer_drive_tier(opportunity.drive_type, ctc, explicit)


def evaluate_offer_policy(profile, opportunity: Opportunity) -> Tuple[bool, Dict]:
    """
    Automated Offer-Cap & Dream-Company Policy Enforcer:
    - Internships are always allowed regardless of placement offer status.
    - For full-time Placements:
      * Unplaced students (no 'Selected' Placement offer) are eligible.
      * Students holding a Super-Dream offer have reached the maximum offer cap.
      * Students holding a Regular or Dream offer may only apply to higher-tier drives
        offering >= 1.5x their highest existing accepted CTC.
    """
    if opportunity.drive_type == "Internship":
        return True, {
            "rule": "Offer-Cap Policy",
            "passed": True,
            "detail": "Internship drives are exempt from full-time placement offer caps — Passed",
        }

    selected_placements = (
        Application.query.join(Opportunity, Application.opportunity_id == Opportunity.id)
        .filter(
            Application.student_id == profile.id,
            Application.status == "Selected",
            Opportunity.drive_type == "Placement",
        )
        .all()
    )

    if not selected_placements:
        return True, {
            "rule": "Offer-Cap Policy",
            "passed": True,
            "detail": "No existing full-time placement offer — Eligible under campus policy",
        }

    policy = get_active_policy()
    max_offers = int(getattr(policy, "max_offers_per_student", 2) or 2)
    multiplier = float(getattr(policy, "upgrade_multiplier", 2.0) or 2.0)
    higher_tier_only = bool(getattr(policy, "allow_higher_tier_only", True))

    if len(selected_placements) >= max_offers:
        return False, {
            "rule": "Offer-Cap Policy",
            "passed": False,
            "expected": f"< {max_offers} placement offer(s)",
            "actual": f"{len(selected_placements)} placement offer(s)",
            "detail": (
                f"Policy Lock: You already hold {len(selected_placements)} placement offer(s) "
                f"(max {max_offers} allowed under campus policy)"
            ),
        }

    # Find highest existing offer
    best_app = max(selected_placements, key=lambda a: get_effective_ctc_lpa(a.opportunity))
    best_opp = best_app.opportunity
    best_ctc = get_effective_ctc_lpa(best_opp)
    best_tier = get_effective_tier(best_opp)

    target_ctc = get_effective_ctc_lpa(opportunity)
    target_tier = get_effective_tier(opportunity)

    if best_tier == "Super-Dream":
        return False, {
            "rule": "Offer-Cap Policy",
            "passed": False,
            "expected": "No Super-Dream offer held",
            "actual": f"Super-Dream ({best_opp.company.name})",
            "detail": (
                f"Policy Lock: You already hold a Super-Dream offer at {best_opp.company.name} "
                f"({best_opp.ctc_or_stipend}). Maximum placement cap reached"
            ),
        }

    required_ctc = round(best_ctc * multiplier, 2) if best_ctc > 0 else 0.0
    tier_blocked = higher_tier_only and (TIER_ORDER.get(target_tier, 1) <= TIER_ORDER.get(best_tier, 1))
    ctc_blocked = required_ctc > 0 and target_ctc < required_ctc

    if tier_blocked or ctc_blocked:
        req_str = f" and ≥ {required_ctc:.2f} LPA ({multiplier:g}× current offer)" if required_ctc > 0 else ""
        return False, {
            "rule": "Offer-Cap Policy",
            "passed": False,
            "expected": f"Higher tier{req_str}",
            "actual": f"{target_tier} ({opportunity.ctc_or_stipend})",
            "detail": (
                f"Policy Lock: You already hold a {best_tier} offer at {best_opp.company.name} "
                f"({best_opp.ctc_or_stipend}). Only higher-tier drives{req_str} are permitted"
            ),
        }

    return True, {
        "rule": "Offer-Cap Policy",
        "passed": True,
        "expected": f"≥ {required_ctc:.2f} LPA ({multiplier:g}× current offer)",
        "actual": f"{target_ctc:.2f} LPA ({target_tier})",
        "detail": (
            f"Dream Upgrade Eligible: {target_tier} ({opportunity.ctc_or_stipend}) exceeds your "
            f"{multiplier:g}× threshold ({required_ctc:.2f} LPA) over {best_opp.company.name} — Passed"
        ),
    }
