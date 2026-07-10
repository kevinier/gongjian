"""RAGFlow 集成与内置简易检索"""

import logging
from typing import Any

import httpx

from app.config import RAGFLOW_API_KEY, RAGFLOW_BASE_URL, RAGFLOW_DATASET_NAME

logger = logging.getLogger(__name__)


class RAGFlowService:
    def __init__(self):
        self.base_url = RAGFLOW_BASE_URL.rstrip("/")
        self.api_key = RAGFLOW_API_KEY
        self.dataset_id: str | None = None
        self._available: bool | None = None

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    async def check_connection(self) -> bool:
        if not self.api_key:
            return False
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    f"{self.base_url}/api/v1/datasets",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    params={"page": 1, "page_size": 1},
                )
                self._available = resp.status_code == 200
                return self._available
        except Exception as e:
            logger.warning("RAGFlow connection failed: %s", e)
            self._available = False
            return False

    async def _ensure_dataset(self) -> str | None:
        if self.dataset_id:
            return self.dataset_id
        if not self.api_key:
            return None
        headers = {"Authorization": f"Bearer {self.api_key}"}
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{self.base_url}/api/v1/datasets",
                headers=headers,
                params={"page": 1, "page_size": 100},
            )
            if resp.status_code == 200:
                data = resp.json()
                datasets = data.get("data", [])
                for ds in datasets:
                    if ds.get("name") == RAGFLOW_DATASET_NAME:
                        self.dataset_id = ds["id"]
                        return self.dataset_id
            create_resp = await client.post(
                f"{self.base_url}/api/v1/datasets",
                headers={**headers, "Content-Type": "application/json"},
                json={
                    "name": RAGFLOW_DATASET_NAME,
                    "description": "共建共享式知识库",
                    "permission": "team",
                    "chunk_method": "naive",
                },
            )
            if create_resp.status_code == 200:
                self.dataset_id = create_resp.json().get("data", {}).get("id")
                return self.dataset_id
        return None

    async def upload_document(
        self, filename: str, content: bytes, display_name: str | None = None
    ) -> str | None:
        dataset_id = await self._ensure_dataset()
        if not dataset_id:
            return None
        headers = {"Authorization": f"Bearer {self.api_key}"}
        files = {"file": (display_name or filename, content)}
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{self.base_url}/api/v1/datasets/{dataset_id}/documents",
                headers=headers,
                files=files,
            )
            if resp.status_code == 200:
                docs = resp.json().get("data", [])
                if docs:
                    doc_id = docs[0].get("id")
                    await self._parse_documents(client, headers, dataset_id, [doc_id])
                    return doc_id
        return None

    async def _parse_documents(
        self, client: httpx.AsyncClient, headers: dict, dataset_id: str, doc_ids: list
    ):
        await client.post(
            f"{self.base_url}/api/v1/datasets/{dataset_id}/chunks",
            headers={**headers, "Content-Type": "application/json"},
            json={"document_ids": doc_ids},
        )

    async def retrieve(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        dataset_id = await self._ensure_dataset()
        if not dataset_id or not self.api_key:
            return []
        headers = {"Authorization": f"Bearer {self.api_key}"}
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{self.base_url}/api/v1/retrieval",
                headers={**headers, "Content-Type": "application/json"},
                json={
                    "question": query,
                    "dataset_ids": [dataset_id],
                    "top_k": top_k,
                    "similarity_threshold": 0.2,
                },
            )
            if resp.status_code != 200:
                return []
            chunks = resp.json().get("data", {}).get("chunks", [])
            return [
                {
                    "title": c.get("document_keyword", c.get("doc_name", "文档")),
                    "snippet": c.get("content", "")[:500],
                    "content": c.get("content", ""),
                    "score": c.get("similarity", 0),
                    "doc_id": c.get("document_id", ""),
                }
                for c in chunks
            ]


from app.services.ocr_service import BOILERPLATE_MARKERS


class LocalSearchService:
    """内置简易检索（RAGFlow 不可用时的 fallback）"""

    STOPWORDS = {
        "一下", "一个", "一些", "什么", "如何", "怎么", "为什么", "是否", "可以",
        "请", "帮", "我", "你", "的", "了", "吗", "呢", "吧", "啊", "是", "有",
        "在", "和", "与", "或", "及", "等", "这", "那", "其", "将", "被", "对",
        "为", "以", "从", "到", "中", "上", "下", "内", "外", "之", "于",
        "调研", "分析", "研究", "了解", "介绍", "总结", "概述", "请问", "告诉",
    }
    GENERIC_TERMS = {
        "行业", "发展", "报告", "市场", "企业", "中国", "全球", "年度", "白皮书",
        "研究", "分析", "趋势", "数据", "政策", "技术", "产业", "经济", "公司",
        "未来", "方向", "领域", "平台", "服务", "系统", "应用", "建设", "管理",
    }
    MIN_RELEVANCE = 0.35

    @staticmethod
    def _doc_search_text(doc) -> str:
        content = doc.content_text or ""
        head = content[:300]
        if len(content) < 500 or any(m in head for m in BOILERPLATE_MARKERS):
            return f"{doc.title} {doc.filename} {doc.summary} {doc.tags}"
        return f"{doc.title} {doc.filename} {doc.summary} {content} {doc.tags}"

    @staticmethod
    def _doc_snippet(doc) -> str:
        content = doc.content_text or ""
        head = content[:300]
        if doc.summary and (
            len(content) < 500 or any(m in head for m in BOILERPLATE_MARKERS)
        ):
            return doc.summary
        return content[:300] or doc.summary or doc.title

    @staticmethod
    def _extract_keywords(text: str) -> list[str]:
        """从查询中提取有效关键词（优先长词、去重、限量）"""
        chinese = "".join(c for c in text if "\u4e00" <= c <= "\u9fff")
        candidates: list[str] = []
        for length in (4, 3, 2):
            for i in range(len(chinese) - length + 1):
                term = chinese[i : i + length]
                if term not in LocalSearchService.STOPWORDS:
                    candidates.append(term)
        # 保留更长、更具体的词，去掉被包含的短词
        seen: set[str] = set()
        filtered: list[str] = []
        for kw in sorted(set(candidates), key=len, reverse=True):
            if kw in seen:
                continue
            if any(kw in other for other in filtered):
                continue
            filtered.append(kw)
            seen.add(kw)
            if len(filtered) >= 6:
                break
        return filtered

    @staticmethod
    def search(query: str, documents: list, top_k: int = 5) -> list[dict]:
        if not query or not documents:
            return []
        keywords = LocalSearchService._extract_keywords(query)
        if not keywords:
            return []

        results = []
        for doc in documents:
            title_text = LocalSearchService._doc_search_text(doc).lower()
            body_text = (doc.content_text or "")[:8000].lower()
            matched = 0
            weighted_score = 0.0
            title_hits = 0

            for kw in keywords:
                kw_lower = kw.lower()
                is_generic = kw in LocalSearchService.GENERIC_TERMS
                weight = 0.2 if is_generic else 1.0
                in_title = kw_lower in title_text
                in_body = kw_lower in body_text
                if in_title or in_body:
                    matched += 1
                    if in_title:
                        weighted_score += weight * 4
                        title_hits += 1
                    else:
                        weighted_score += weight

            # 相关度：标题命中加权，避免被泛词稀释
            specific_kws = [k for k in keywords if k not in LocalSearchService.GENERIC_TERMS]
            denom = max(len(specific_kws), 1)
            specific_matched = sum(
                1 for kw in specific_kws
                if kw.lower() in title_text or kw.lower() in body_text
            )
            relevance = specific_matched / denom
            if title_hits >= 2:
                relevance = min(1.0, relevance + 0.3)
            elif title_hits == 1 and specific_matched >= 1:
                relevance = min(1.0, relevance + 0.2)

            if relevance < LocalSearchService.MIN_RELEVANCE:
                continue

            snippet = LocalSearchService._doc_snippet(doc)
            body = doc.content_text or ""
            results.append(
                {
                    "document_id": doc.id,
                    "title": doc.title,
                    "snippet": snippet,
                    "content": doc.summary or body[:2000],
                    "score": round(weighted_score, 2),
                    "relevance": round(relevance, 2),
                }
            )

        results.sort(key=lambda x: (x["relevance"], x["score"]), reverse=True)
        return results[:top_k]


ragflow_service = RAGFlowService()
local_search = LocalSearchService()
