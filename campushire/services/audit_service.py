import json
from typing import Any, Optional
from campushire.extensions import db
from campushire.models import AuditLog


def _serialize_val(val: Any) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, str):
        return val
    try:
        return json.dumps(val, default=str)
    except Exception:
        return str(val)


def log_audit_event(
    user_id: Optional[int],
    action: str,
    entity: str,
    entity_id: Optional[int] = None,
    before: Any = None,
    after: Any = None,
    commit: bool = False,
) -> AuditLog:
    """Record an immutable audit log entry for sensitive actions and overrides."""
    entry = AuditLog(
        user_id=user_id,
        action=action[:80],
        entity=entity[:60],
        entity_id=entity_id,
        before=_serialize_val(before),
        after=_serialize_val(after),
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry
