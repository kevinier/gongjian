"""分类管理"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import DEFAULT_CATEGORIES
from app.database import get_db
from app.models import Category, Document
from app.schemas import CategoryOut

router = APIRouter(prefix="/api/categories", tags=["categories"])


def _ensure_default_categories(db: Session):
    for name in DEFAULT_CATEGORIES:
        if not db.query(Category).filter(Category.name == name).first():
            icons = {
                "政策法规": "📜", "技术文档": "💻", "培训资料": "📚",
                "案例研究": "🔍", "操作手册": "📋", "研究报告": "📊",
                "会议纪要": "📝", "其他": "📁",
            }
            db.add(Category(name=name, icon=icons.get(name, "📁")))
    db.commit()


@router.get("", response_model=list[CategoryOut])
def list_categories(db: Session = Depends(get_db)):
    _ensure_default_categories(db)
    cats = db.query(Category).order_by(Category.doc_count.desc()).all()
    return cats


@router.get("/{cat_id}/documents")
def category_documents(cat_id: int, db: Session = Depends(get_db)):
    cat = db.query(Category).filter(Category.id == cat_id).first()
    if not cat:
        raise HTTPException(404, "分类不存在")
    docs = (
        db.query(Document)
        .filter(Document.category_id == cat_id, Document.status == "ready")
        .order_by(Document.created_at.desc())
        .all()
    )
    return {"category": cat.name, "documents": docs}
