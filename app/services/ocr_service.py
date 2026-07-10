"""OCR 服务：处理扫描版 PDF 与图片"""

import logging
import shutil
from pathlib import Path

from app.config import OCR_DPI, OCR_ENABLED, OCR_LANG, OCR_MAX_PAGES

logger = logging.getLogger(__name__)

BOILERPLATE_MARKERS = (
    "行业报告资源群",
    "免责申明",
    "微信扫码 行研无忧",
    "知识星球",
    "进群福利",
)


def ocr_available() -> bool:
    if not OCR_ENABLED:
        return False
    return shutil.which("tesseract") is not None


def is_low_quality_text(text: str) -> bool:
    cleaned = (text or "").strip()
    if len(cleaned) < 200:
        return True
    if len(cleaned) >= 2000:
        return False
    head = cleaned[:400]
    hits = sum(1 for m in BOILERPLATE_MARKERS if m in head)
    if hits >= 2:
        return True
    if hits >= 1 and len(cleaned) < 800:
        return True
    return False


def ocr_image(image_path: Path) -> str:
    import pytesseract
    from PIL import Image

    pytesseract.pytesseract.tesseract_cmd = shutil.which("tesseract") or "tesseract"
    img = Image.open(image_path)
    return pytesseract.image_to_string(img, lang=OCR_LANG)


def ocr_pdf(file_path: Path, max_pages: int | None = None) -> str:
    import pytesseract
    from pdf2image import convert_from_path, pdfinfo_from_path

    if not ocr_available():
        logger.warning("OCR not available, skipping %s", file_path.name)
        return ""

    pytesseract.pytesseract.tesseract_cmd = shutil.which("tesseract") or "tesseract"
    limit = max_pages or OCR_MAX_PAGES

    try:
        info = pdfinfo_from_path(str(file_path))
        total_pages = int(info.get("Pages", limit))
    except Exception:
        total_pages = limit

    pages_to_scan = min(total_pages, limit)
    logger.info(
        "OCR PDF %s: %s/%s pages at %sdpi",
        file_path.name, pages_to_scan, total_pages, OCR_DPI,
    )

    parts: list[str] = []
    for page in range(1, pages_to_scan + 1):
        try:
            images = convert_from_path(
                str(file_path),
                dpi=OCR_DPI,
                first_page=page,
                last_page=page,
                fmt="jpeg",
            )
            if not images:
                continue
            text = pytesseract.image_to_string(images[0], lang=OCR_LANG)
            if text and text.strip():
                parts.append(text.strip())
            logger.info("OCR page %s/%s: %s chars", page, pages_to_scan, len(text or ""))
        except Exception as e:
            logger.warning("OCR page %s failed: %s", page, e)

    return "\n\n".join(parts)
