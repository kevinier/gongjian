"""共建智库 - 主入口"""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import APP_NAME
from app.database import init_db
from app.routers import categories, chat, documents, system, xiaozhi
from app.services.document_processor import start_processor

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    processor_task = asyncio.create_task(start_processor())
    yield
    processor_task.cancel()


app = FastAPI(title=APP_NAME, description="共建共享式知识库", lifespan=lifespan)

app.include_router(documents.router)
app.include_router(categories.router)
app.include_router(chat.router)
app.include_router(system.router)
app.include_router(xiaozhi.router)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")
