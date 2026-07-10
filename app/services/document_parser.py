"""文档文本提取：原生解析 + OCR 回退"""

import logging
from pathlib import Path

from app.config import OCR_MAX_PAGES, TEXT_MAX_CHARS
from app.services.ocr_service import is_low_quality_text, ocr_available, ocr_image, ocr_pdf

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def _extract_pdf_native(file_path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(file_path))
    parts = []
    for page in reader.pages[:50]:
        text = page.extract_text()
        if text:
            parts.append(text)
    return "\n".join(parts)


def extract_text(file_path: Path, file_type: str = "", force_ocr: bool = False) -> tuple[str, str]:
    """
    提取文档文本。
    返回 (text, method)，method 为 native / ocr / none
    """
    suffix = file_path.suffix.lower()
    try:
        if suffix in (".txt", ".md", ".csv", ".json", ".xml", ".html"):
            text = file_path.read_text(encoding="utf-8", errors="ignore")
            return text[:TEXT_MAX_CHARS], "native"

        if suffix == ".pdf":
            native = _extract_pdf_native(file_path)
            if not force_ocr and native.strip() and not is_low_quality_text(native):
                return native[:TEXT_MAX_CHARS], "native"

            if ocr_available():
                logger.info("PDF fallback to OCR: %s (force=%s)", file_path.name, force_ocr)
                ocr_text = ocr_pdf(file_path, OCR_MAX_PAGES)
                if ocr_text.strip():
                    return ocr_text[:TEXT_MAX_CHARS], "ocr"
                if native.strip():
                    return native[:TEXT_MAX_CHARS], "native"

            return native[:TEXT_MAX_CHARS], "native" if native.strip() else "none"

        if suffix in (".docx", ".doc"):
            from docx import Document

            doc = Document(str(file_path))
            text = "\n".join(p.text for p in doc.paragraphs if p.text)
            return text[:TEXT_MAX_CHARS], "native"

        if suffix in IMAGE_EXTENSIONS:
            if ocr_available():
                text = ocr_image(file_path)
                return text[:TEXT_MAX_CHARS], "ocr" if text.strip() else "none"
            return "", "none"

    except Exception as e:
        logger.exception("Text extraction failed for %s: %s", file_path.name, e)

    return "", "none"
