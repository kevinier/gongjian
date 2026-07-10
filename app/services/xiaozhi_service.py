"""小智 Agent MCP 工具接口"""

import json
import logging
from typing import Any

from app.config import XIAOZHI_AGENT_ID, XIAOZHI_SERVER_URL
from app.services.llm_service import llm_service
from app.services.ragflow_service import local_search, ragflow_service

logger = logging.getLogger(__name__)


class XiaozhiService:
    """为小智 Agent 提供知识库检索 MCP 工具"""

    MCP_TOOLS = [
        {
            "name": "search_knowledge",
            "description": "在共建智库知识库中搜索相关资料，用于回答用户问题",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索查询语句"},
                    "top_k": {
                        "type": "integer",
                        "description": "返回结果数量",
                        "default": 5,
                    },
                    "category": {
                        "type": "string",
                        "description": "可选，限定分类名称",
                    },
                },
                "required": ["query"],
            },
        },
        {
            "name": "ask_knowledge",
            "description": "基于知识库资料回答用户问题",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "用户问题"},
                },
                "required": ["question"],
            },
        },
    ]

    @property
    def configured(self) -> bool:
        return bool(XIAOZHI_SERVER_URL)

    async def handle_tool_call(
        self, tool_name: str, arguments: dict, db=None
    ) -> dict[str, Any]:
        if tool_name == "search_knowledge":
            return await self._search_knowledge(arguments, db)
        if tool_name == "ask_knowledge":
            return await self._ask_knowledge(arguments, db)
        return {"error": f"Unknown tool: {tool_name}"}

    async def _search_knowledge(self, args: dict, db) -> dict:
        query = args.get("query", "")
        top_k = args.get("top_k", 5)
        category = args.get("category")

        from app.models import Category, Document

        docs_query = db.query(Document).filter(Document.status == "ready")
        if category:
            cat = db.query(Category).filter(Category.name == category).first()
            if cat:
                docs_query = docs_query.filter(Document.category_id == cat.id)
        docs = docs_query.all()

        if ragflow_service.available:
            results = await ragflow_service.retrieve(query, top_k)
        else:
            results = local_search.search(query, docs, top_k)

        return {
            "query": query,
            "results": [
                {
                    "title": r.get("title"),
                    "snippet": r.get("snippet", "")[:300],
                    "score": r.get("score", 0),
                }
                for r in results
            ],
            "total": len(results),
        }

    async def _ask_knowledge(self, args: dict, db) -> dict:
        question = args.get("question", "")
        search_result = await self._search_knowledge(
            {"query": question, "top_k": 5}, db
        )
        chunks = [
            {"title": r["title"], "content": r["snippet"]}
            for r in search_result.get("results", [])
        ]
        answer = await llm_service.chat(question, chunks)
        return {"question": question, "answer": answer, "sources": chunks}

    def get_mcp_manifest(self) -> dict:
        return {
            "name": "共建智库",
            "version": "1.0.0",
            "description": "共建共享式知识库 MCP 服务，供小智 Agent 调用",
            "tools": self.MCP_TOOLS,
            "xiaozhi_server": XIAOZHI_SERVER_URL or None,
            "xiaozhi_agent_id": XIAOZHI_AGENT_ID or None,
        }

    async def proxy_to_xiaozhi(self, message: str) -> dict | None:
        """转发消息到小智服务端（如已配置）"""
        if not XIAOZHI_SERVER_URL:
            return None
        import httpx

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(
                    f"{XIAOZHI_SERVER_URL.rstrip('/')}/api/chat",
                    json={"message": message, "agent_id": XIAOZHI_AGENT_ID},
                )
                if resp.status_code == 200:
                    return resp.json()
        except Exception as e:
            logger.warning("Xiaozhi proxy failed: %s", e)
        return None


xiaozhi_service = XiaozhiService()
