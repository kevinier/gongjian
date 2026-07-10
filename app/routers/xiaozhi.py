"""小智 Agent MCP 接口与语音 WebSocket"""

import json
import logging

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.models import Conversation, Message
from app.services.llm_service import llm_service
from app.services.ragflow_service import local_search, ragflow_service
from app.services.xiaozhi_service import xiaozhi_service

logger = logging.getLogger(__name__)
router = APIRouter(tags=["xiaozhi"])


@router.get("/api/mcp/manifest")
def mcp_manifest():
    return xiaozhi_service.get_mcp_manifest()


@router.post("/api/mcp/tools/call")
async def mcp_tool_call(payload: dict, db: Session = Depends(get_db)):
    tool_name = payload.get("name", "")
    arguments = payload.get("arguments", {})
    result = await xiaozhi_service.handle_tool_call(tool_name, arguments, db)
    return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}


@router.get("/api/xiaozhi/status")
async def xiaozhi_status():
    ragflow_ok = await ragflow_service.check_connection() if ragflow_service.available else False
    return {
        "xiaozhi_configured": xiaozhi_service.configured,
        "ragflow_available": ragflow_ok,
        "llm_available": llm_service.available,
        "mcp_tools": [t["name"] for t in xiaozhi_service.MCP_TOOLS],
    }


@router.websocket("/ws/voice")
async def voice_chat(websocket: WebSocket):
    """语音对话 WebSocket：接收文本（浏览器 STT 结果），返回 RAG 回答"""
    await websocket.accept()
    db = SessionLocal()
    conv = Conversation(title="语音对话", mode="voice")
    db.add(conv)
    db.commit()
    db.refresh(conv)

    try:
        await websocket.send_json({
            "type": "connected",
            "conversation_id": conv.id,
            "message": "语音助手已就绪，请开始说话",
        })

        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type", "text")

            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            if msg_type == "end":
                break

            user_text = data.get("text", "").strip()
            if not user_text:
                continue

            db.add(Message(conversation_id=conv.id, role="user", content=user_text))
            db.commit()

            await websocket.send_json({"type": "listening_done", "text": user_text})

            from app.models import Document
            docs = db.query(Document).filter(Document.status == "ready").all()
            if ragflow_service.available:
                chunks = await ragflow_service.retrieve(user_text, 5)
            else:
                chunks = local_search.search(user_text, docs, 5)

            history = [
                {"role": m.role, "content": m.content}
                for m in db.query(Message)
                .filter(Message.conversation_id == conv.id)
                .order_by(Message.created_at)
                .all()[:-1]
            ]
            reply = await llm_service.chat(user_text, chunks, history)

            sources = [
                {"title": c.get("title"), "snippet": c.get("snippet", "")[:200]}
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
            db.commit()

            await websocket.send_json({
                "type": "response",
                "text": reply,
                "sources": sources,
                "conversation_id": conv.id,
            })

    except WebSocketDisconnect:
        logger.info("Voice WebSocket disconnected, conv_id=%s", conv.id)
    except Exception as e:
        logger.error("Voice WebSocket error: %s", e)
        try:
            await websocket.send_json({"type": "error", "message": str(e)})
        except Exception:
            pass
    finally:
        db.close()
