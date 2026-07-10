"""文档处理队列：上传后自动解析、分类，重启后恢复 pending 任务"""

import asyncio
import logging
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import DATABASE_URL
from app.models import Category, Document
from app.services.document_parser import extract_text
from app.services.llm_service import llm_service
from app.services.ocr_service import is_low_quality_text
from app.services.ragflow_service import ragflow_service

logger = logging.getLogger(__name__)

_engine = create_engine(DATABASE_URL, pool_pre_ping=True)
_Session = sessionmaker(bind=_engine)
_queue: asyncio.Queue[int] = asyncio.Queue()
_force_ocr_ids: set[int] = set()
_processing_ids: set[int] = set()
CONCURRENCY = 1


async def process_document(doc_id: int) -> bool:
    db = _Session()
    force_ocr = doc_id in _force_ocr_ids
    _force_ocr_ids.discard(doc_id)
    try:
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if not doc:
            return True
        if doc.status == "ready" and not force_ocr:
            return True

        logger.info("Processing document %s: %s (ocr=%s)", doc_id, doc.filename, force_ocr)
        doc.status = "processing"
        db.commit()

        content, method = await asyncio.wait_for(
            asyncio.to_thread(
                extract_text,
                Path(doc.file_path),
                doc.file_type,
                force_ocr,
            ),
            timeout=600,
        )
        doc.content_text = content
        doc.extract_method = method

        classification = await llm_service.classify_document(doc.title, content)
        doc.title = classification.get("title", doc.title)
        doc.summary = classification.get("summary", "")
        tags = classification.get("tags", [])
        tag_str = ",".join(tags) if isinstance(tags, list) else str(tags)
        if method == "ocr" and "OCR" not in tag_str:
            tag_str = f"OCR,{tag_str}" if tag_str else "OCR"
        doc.tags = tag_str

        cat_name = classification.get("category", "其他")
        category = db.query(Category).filter(Category.name == cat_name).first()
        if not category:
            icons = {
                "政策法规": "📜", "技术文档": "💻", "培训资料": "📚",
                "案例研究": "🔍", "操作手册": "📋", "研究报告": "📊",
                "会议纪要": "📝", "其他": "📁",
            }
            category = Category(
                name=cat_name,
                description=f"自动分类：{cat_name}",
                icon=icons.get(cat_name, "📁"),
            )
            db.add(category)
            db.flush()

        if doc.category_id and doc.category_id != category.id:
            old_cat = db.query(Category).filter(Category.id == doc.category_id).first()
            if old_cat:
                old_cat.doc_count = max(0, old_cat.doc_count - 1)

        doc.category_id = category.id

        if ragflow_service.available:
            file_bytes = Path(doc.file_path).read_bytes()
            rag_id = await ragflow_service.upload_document(
                doc.filename, file_bytes, doc.title
            )
            if rag_id:
                doc.ragflow_doc_id = rag_id

        doc.status = "ready"
        db.commit()

        category.doc_count = db.query(Document).filter(
            Document.category_id == category.id, Document.status == "ready"
        ).count()
        db.commit()
        logger.info(
            "Document %s ready [%s, %s chars]: %s",
            doc_id, method, len(content), doc.title,
        )
        return True
    except Exception as e:
        logger.exception("Document %s processing failed: %s", doc_id, e)
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if doc:
            doc.status = "error"
            doc.summary = f"处理失败: {e}"
            db.commit()
        return False
    finally:
        db.close()


async def _worker(worker_id: int):
    while True:
        doc_id = await _queue.get()
        try:
            if doc_id not in _processing_ids:
                _processing_ids.add(doc_id)
                await process_document(doc_id)
        finally:
            _processing_ids.discard(doc_id)
            _queue.task_done()


async def enqueue_document(doc_id: int, force_ocr: bool = False):
    db = _Session()
    try:
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if not doc:
            return
        if force_ocr:
            _force_ocr_ids.add(doc_id)
            doc.status = "pending"
            db.commit()
            await _queue.put(doc_id)
        elif doc.status in ("pending", "error"):
            await _queue.put(doc_id)
    finally:
        db.close()


async def enqueue_pending_documents():
    db = _Session()
    try:
        stuck = (
            db.query(Document)
            .filter(Document.status.in_(["pending", "processing", "error"]))
            .order_by(Document.id)
            .all()
        )
        queued = 0
        for doc in stuck:
            content_len = len(doc.content_text or "")
            # 已有完整正文的文档无需重复处理
            if (
                doc.status in ("pending", "processing")
                and content_len >= 2000
                and doc.extract_method in ("native", "", "none")
            ):
                doc.status = "ready"
                continue
            if doc.status == "processing":
                doc.status = "pending"
            if doc.status == "error":
                doc.status = "pending"
            await _queue.put(doc.id)
            queued += 1
        if stuck:
            db.commit()
            logger.info("Enqueued %s pending documents for processing", queued)
    finally:
        db.close()


async def enqueue_ocr_candidates() -> int:
    """将正文质量差的已就绪 PDF/图片重新 OCR 处理"""
    db = _Session()
    count = 0
    try:
        candidates = (
            db.query(Document)
            .filter(Document.status == "ready")
            .filter(Document.file_type.in_(["pdf", "png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"]))
            .all()
        )
        for doc in candidates:
            content_len = len(doc.content_text or "")
            if doc.extract_method == "ocr" and content_len >= 500:
                continue
            if doc.extract_method == "native" and content_len >= 2000:
                continue
            if is_low_quality_text(doc.content_text or ""):
                _force_ocr_ids.add(doc.id)
                doc.status = "pending"
                await _queue.put(doc.id)
                count += 1
        if count:
            db.commit()
            logger.info("Enqueued %s documents for OCR reprocessing", count)
    finally:
        db.close()
    return count


async def start_processor():
    workers = [asyncio.create_task(_worker(i)) for i in range(CONCURRENCY)]
    await enqueue_pending_documents()
    ocr_count = await enqueue_ocr_candidates()
    if ocr_count:
        logger.info("Auto OCR reprocessing started for %s documents", ocr_count)
    await asyncio.gather(*workers)


async def get_queue_status() -> dict:
    db = _Session()
    try:
        pending = db.query(Document).filter(Document.status == "pending").count()
        processing = db.query(Document).filter(Document.status == "processing").count()
        ready = db.query(Document).filter(Document.status == "ready").count()
        error = db.query(Document).filter(Document.status == "error").count()
        ocr_done = db.query(Document).filter(Document.extract_method == "ocr").count()
        return {
            "queue_size": _queue.qsize(),
            "pending": pending,
            "processing": processing,
            "ready": ready,
            "error": error,
            "ocr_documents": ocr_done,
            "ocr_queue": len(_force_ocr_ids),
        }
    finally:
        db.close()
