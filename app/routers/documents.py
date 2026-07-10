"""文档上传与管理"""

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config import MAX_UPLOAD_SIZE_MB, UPLOAD_DIR
from app.database import get_db
from app.models import Category, Document, User
from app.schemas import DocumentDetail, DocumentOut
from app.services.document_processor import (
    enqueue_document,
    enqueue_ocr_candidates,
    enqueue_pending_documents,
    get_queue_status,
)

router = APIRouter(prefix="/api/documents", tags=["documents"])

ALLOWED_EXTENSIONS = {
    ".txt", ".md", ".pdf", ".docx", ".doc", ".csv", ".json", ".html", ".xml",
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff",
}


@router.get("/processing-status")
async def processing_status():
    return await get_queue_status()


@router.post("/reprocess-ocr")
async def reprocess_ocr():
    count = await enqueue_ocr_candidates()
    return {"ok": True, "message": f"已将 {count} 份扫描版文档加入 OCR 处理队列", "count": count}


@router.post("/reprocess-pending")
async def reprocess_pending():
    await enqueue_pending_documents()
    return {"ok": True, "message": "已重新加入处理队列"}


@router.post("/upload", response_model=DocumentOut)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(""),
    username: str = Form("anonymous"),
    db: Session = Depends(get_db),
):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"不支持的文件类型: {suffix}")

    content = await file.read()
    if len(content) > MAX_UPLOAD_SIZE_MB * 1024 * 1024:
        raise HTTPException(400, f"文件大小超过 {MAX_UPLOAD_SIZE_MB}MB 限制")

    user = db.query(User).filter(User.username == username).first()
    if not user:
        user = User(username=username, display_name=username)
        db.add(user)
        db.flush()

    safe_name = f"{uuid.uuid4().hex}{suffix}"
    save_path = UPLOAD_DIR / safe_name
    save_path.write_bytes(content)

    doc = Document(
        title=title or Path(file.filename).stem,
        filename=file.filename or safe_name,
        file_path=str(save_path),
        file_type=suffix.lstrip("."),
        file_size=len(content),
        status="pending",
        uploader_id=user.id,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    await enqueue_document(doc.id)
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(
    category_id: int | None = None,
    status: str | None = None,
    q: str | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    query = db.query(Document)
    if category_id:
        query = query.filter(Document.category_id == category_id)
    if status:
        query = query.filter(Document.status == status)
    if q:
        query = query.filter(
            Document.title.contains(q) | Document.summary.contains(q) | Document.tags.contains(q)
        )
    return query.order_by(Document.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(doc_id: int, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(404, "文档不存在")
    return DocumentDetail(
        **{c.name: getattr(doc, c.name) for c in Document.__table__.columns},
        content_preview=doc.content_text[:1000],
    )


@router.delete("/{doc_id}")
def delete_document(doc_id: int, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(404, "文档不存在")
    if doc.category_id:
        cat = db.query(Category).filter(Category.id == doc.category_id).first()
        if cat:
            cat.doc_count = max(0, cat.doc_count - 1)
    Path(doc.file_path).unlink(missing_ok=True)
    db.delete(doc)
    db.commit()
    return {"ok": True}
