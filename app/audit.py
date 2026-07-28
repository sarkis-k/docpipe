from sqlalchemy.orm import Session

from app.models import AuditLog


def log(session: Session, action: str, detail: dict, actor: str = "system") -> None:
    session.add(AuditLog(action=action, detail=detail, actor=actor))
    session.commit()
