from app import db
from app.models import AuditLog


def log_event(user_id, action, target_type, target_id, outcome="success"):
    event = AuditLog(
        user_id=user_id,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        outcome=outcome,
    )
    db.session.add(event)
    db.session.commit()
    return event
