"""Pydantic 请求/响应模型"""

from datetime import datetime

from pydantic import BaseModel, Field


class UserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    display_name: str = ""


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    created_at: datetime

    model_config = {"from_attributes": True}


class CategoryOut(BaseModel):
    id: int
    name: str
    description: str
    icon: str
    doc_count: int

    model_config = {"from_attributes": True}


class DocumentOut(BaseModel):
    id: int
    title: str
    filename: str
    file_type: str
    file_size: int
    summary: str
    tags: str
    status: str
    category_id: int | None
    uploader_id: int | None
    extract_method: str = ""
    created_at: datetime

    model_config = {"from_attributes": True}


class DocumentDetail(DocumentOut):
    content_preview: str = ""


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    conversation_id: int | None = None
    user_id: int | None = None
    category_id: int | None = None


class ChatResponse(BaseModel):
    conversation_id: int
    reply: str
    sources: list[dict] = []


class ConversationOut(BaseModel):
    id: int
    title: str
    mode: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0

    model_config = {"from_attributes": True}


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    sources: str
    created_at: datetime

    model_config = {"from_attributes": True}


class SearchRequest(BaseModel):
    query: str
    top_k: int = 5
    category_id: int | None = None


class SearchResult(BaseModel):
    document_id: int
    title: str
    snippet: str
    score: float = 0.0


class StatsOut(BaseModel):
    total_documents: int
    total_categories: int
    total_conversations: int
    pending_documents: int
