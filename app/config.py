"""应用配置"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

APP_NAME = os.getenv("APP_NAME", "共建智库")
APP_SECRET = os.getenv("APP_SECRET", "dev-secret")
DATABASE_URL = os.getenv(
    "DATABASE_URL", "mysql+pymysql://dev:devpass@localhost:3308/gongjian_kb"
)

LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

RAGFLOW_BASE_URL = os.getenv("RAGFLOW_BASE_URL", "http://localhost:9380")
RAGFLOW_API_KEY = os.getenv("RAGFLOW_API_KEY", "")
RAGFLOW_DATASET_NAME = os.getenv("RAGFLOW_DATASET_NAME", "共建智库")

XIAOZHI_SERVER_URL = os.getenv("XIAOZHI_SERVER_URL", "")
XIAOZHI_AGENT_ID = os.getenv("XIAOZHI_AGENT_ID", "")

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(BASE_DIR / "uploads")))
MAX_UPLOAD_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", "50"))
TEXT_MAX_CHARS = int(os.getenv("TEXT_MAX_CHARS", "30000"))

# OCR（扫描版 PDF / 图片）
OCR_ENABLED = os.getenv("OCR_ENABLED", "true").lower() in ("1", "true", "yes")
OCR_LANG = os.getenv("OCR_LANG", "chi_sim+eng")
OCR_MAX_PAGES = int(os.getenv("OCR_MAX_PAGES", "8"))
OCR_DPI = int(os.getenv("OCR_DPI", "150"))

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# LLM 分类预设标签
DEFAULT_CATEGORIES = [
    "政策法规",
    "技术文档",
    "培训资料",
    "案例研究",
    "操作手册",
    "研究报告",
    "会议纪要",
    "其他",
]
