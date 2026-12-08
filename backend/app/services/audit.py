import uuid

from sqlalchemy.orm import Session

from ..models import AuditLog


def log(db: Session, actor: str, action: str, *, order_id: uuid.UUID | None = None,
        event_id: uuid.UUID | None = None, **detail) -> None:
    """Add an audit row to the current transaction (committed by the caller)."""
    db.add(AuditLog(actor=actor, action=action, order_id=order_id, event_id=event_id,
                    detail={k: str(v) for k, v in detail.items()}))
