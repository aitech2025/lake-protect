"""Ask GeoGuard (D-071): GET /copilot/status, POST /copilot/ask. Read-only; every question is audited."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app import copilot
from app.audit import chain
from app.clock import utcnow
from app.config import settings
from app.db import get_db
from app.models import User
from app.security import current_user

router = APIRouter(prefix="/copilot", tags=["copilot"])


@router.get("/status")
def status(user: User = Depends(current_user)) -> dict:
    return {"configured": copilot.configured(), "model": settings.copilot_model}


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(max_length=1000)
    answer: str = Field(max_length=6000)


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=3, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=6)
    language: str = Field(default="en", pattern="^(en|te)$")


@router.post("/ask")
def ask(body: AskIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    try:
        out = copilot.ask(db, user, body.question.strip(), history=[t.model_dump() for t in body.history],
                          language=body.language, now=utcnow())
    except copilot.CopilotError as exc:  # nothing was written: the copilot only reads
        chain.record(db, actor_id=user.id, action="copilot.failed", entity="copilot", details={"question": body.question, "error": str(exc)})
        db.commit()
        raise HTTPException(exc.status_code, str(exc)) from exc
    chain.record(db, actor_id=user.id, action="copilot.asked", entity="copilot",
                 details={"question": body.question, "search": out["plan"], "counts": out["counts"], "model": settings.copilot_model})
    db.commit()
    return out
