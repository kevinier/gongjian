"""统计与用户"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Category, Conversation, Document, User
from app.schemas import StatsOut, UserCreate, UserOut
from app.services.llm_service import llm_service
from app.services.ragflow_service import ragflow_service

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/stats", response_model=StatsOut)
def get_stats(db: Session = Depends(get_db)):
    return StatsOut(
        total_documents=db.query(Document).filter(Document.status == "ready").count(),
        total_categories=db.query(Category).count(),
        total_conversations=db.query(Conversation).count(),
        pending_documents=db.query(Document).filter(Document.status == "pending").count(),
    )


@router.post("/users", response_model=UserOut)
def create_user(req: UserCreate, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.username == req.username).first()
    if existing:
        return existing
    user = User(username=req.username, display_name=req.display_name or req.username)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.get("/health")
async def health():
    ragflow_ok = False
    if ragflow_service.available:
        ragflow_ok = await ragflow_service.check_connection()
    return {
        "status": "ok",
        "ragflow": "connected" if ragflow_ok else "fallback",
        "llm": "configured" if llm_service.available else "not_configured",
    }
