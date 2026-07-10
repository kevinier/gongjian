"""对话与检索"""

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Conversation, Document, Message, User
from app.schemas import (
    ChatRequest,
    ChatResponse,
    ConversationOut,
    MessageOut,
    SearchRequest,
    SearchResult,
)
from app.services.llm_service import llm_service
from app.services.ragflow_service import local_search, ragflow_service

router = APIRouter(prefix="/api/chat", tags=["chat"])


async def _retrieve(query: str, db: Session, category_id: int | None = None, top_k: int = 5):
    docs_query = db.query(Document).filter(Document.status == "ready")
    if category_id:
        docs_query = docs_query.filter(Document.category_id == category_id)
    docs = docs_query.all()

    if ragflow_service.available:
        results = await ragflow_service.retrieve(query, top_k)
        for r in results:
            title = r.get("title", "")
            for d in docs:
                if d.title in title or title in d.title:
                    r["document_id"] = d.id
                    break
        return results
    return local_search.search(query, docs, top_k)


@router.post("", response_model=ChatResponse)
async def chat(req: ChatRequest, db: Session = Depends(get_db)):
    conv = None
    if req.conversation_id:
        conv = db.query(Conversation).filter(Conversation.id == req.conversation_id).first()
    if not conv:
        conv = Conversation(title="新对话", user_id=req.user_id, mode="text")
        db.add(conv)
        db.flush()

    db.add(Message(conversation_id=conv.id, role="user", content=req.message))
    db.flush()

    chunks = await _retrieve(req.message, db, req.category_id)
    history = [
        {"role": m.role, "content": m.content}
        for m in db.query(Message)
        .filter(Message.conversation_id == conv.id)
        .order_by(Message.created_at)
        .all()[:-1]
    ]
    reply = await llm_service.chat(req.message, chunks, history)

    sources = [
        {"title": c.get("title"), "snippet": c.get("snippet", "")[:200], "score": c.get("score", 0)}
        for c in chunks[:3]
    ]
    db.add(
        Message(
            conversation_id=conv.id,
            role="assistant",
            content=reply,
            sources=json.dumps(sources, ensure_ascii=False),
        )
    )

    if conv.title == "新对话":
        conv.title = await llm_service.generate_conversation_title(req.message)

    db.commit()
    return ChatResponse(conversation_id=conv.id, reply=reply, sources=sources)


@router.post("/search", response_model=list[SearchResult])
async def search(req: SearchRequest, db: Session = Depends(get_db)):
    results = await _retrieve(req.query, db, req.category_id, req.top_k)
    return [
        SearchResult(
            document_id=r.get("document_id", 0),
            title=r.get("title", ""),
            snippet=r.get("snippet", "")[:300],
            score=float(r.get("score", 0)),
        )
        for r in results
    ]


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(user_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(Conversation)
    if user_id:
        q = q.filter(Conversation.user_id == user_id)
    convs = q.order_by(Conversation.updated_at.desc()).limit(50).all()
    return [
        ConversationOut(
            id=c.id,
            title=c.title,
            mode=c.mode,
            created_at=c.created_at,
            updated_at=c.updated_at,
            message_count=len(c.messages),
        )
        for c in convs
    ]


@router.get("/conversations/{conv_id}/messages", response_model=list[MessageOut])
def get_messages(conv_id: int, db: Session = Depends(get_db)):
    conv = db.query(Conversation).filter(Conversation.id == conv_id).first()
    if not conv:
        raise HTTPException(404, "对话不存在")
    return conv.messages


@router.get("/conversations/{conv_id}/export")
def export_conversation(conv_id: int, db: Session = Depends(get_db)):
    conv = db.query(Conversation).filter(Conversation.id == conv_id).first()
    if not conv:
        raise HTTPException(404, "对话不存在")

    lines = [
        f"# {conv.title}",
        "",
        f"> 导出时间：{conv.updated_at.strftime('%Y-%m-%d %H:%M:%S')}",
        f"> 对话模式：{'语音' if conv.mode == 'voice' else '文字'}",
        "",
        "---",
        "",
    ]
    for msg in conv.messages:
        role_label = "用户" if msg.role == "user" else "助手"
        lines.append(f"## {role_label}")
        lines.append("")
        lines.append(msg.content)
        lines.append("")
        if msg.sources and msg.role == "assistant":
            try:
                sources = json.loads(msg.sources)
                if sources:
                    lines.append("**参考来源：**")
                    for s in sources:
                        lines.append(f"- {s.get('title', '未知')}")
                    lines.append("")
            except json.JSONDecodeError:
                pass
        lines.append("---")
        lines.append("")

    content = "\n".join(lines)
    filename = f"对话_{conv.title}_{conv.id}.md"
    return PlainTextResponse(
        content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete("/conversations/{conv_id}")
def delete_conversation(conv_id: int, db: Session = Depends(get_db)):
    conv = db.query(Conversation).filter(Conversation.id == conv_id).first()
    if not conv:
        raise HTTPException(404, "对话不存在")
    db.delete(conv)
    db.commit()
    return {"ok": True}
