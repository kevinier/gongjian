"""LLM 服务：分类整理与对话生成"""

import json
import logging

from openai import AsyncOpenAI

from app.config import DEFAULT_CATEGORIES, LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

logger = logging.getLogger(__name__)


class LLMService:
    def __init__(self):
        self.client = None
        if LLM_API_KEY and LLM_API_KEY not in ("", "sk-your-key", "your-api-key"):
            self.client = AsyncOpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)

    @property
    def available(self) -> bool:
        return self.client is not None

    async def classify_document(self, title: str, content: str) -> dict:
        """利用 LLM 对文档进行分类、摘要和标签提取"""
        if not self.client:
            return self._fallback_classify(title, content)

        categories_str = "、".join(DEFAULT_CATEGORIES)
        prompt = f"""请分析以下文档，返回 JSON 格式（不要 markdown 代码块）：
{{
  "category": "从以下分类中选择一个：{categories_str}",
  "title": "优化后的文档标题",
  "summary": "100字以内的摘要",
  "tags": ["标签1", "标签2", "标签3"]
}}

文档标题：{title}
文档内容（前3000字）：
{content[:3000]}"""

        try:
            resp = await self.client.chat.completions.create(
                model=LLM_MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
                max_tokens=500,
            )
            text = resp.choices[0].message.content.strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            return json.loads(text)
        except Exception as e:
            logger.warning("LLM classify failed: %s", e)
            return self._fallback_classify(title, content)

    def _fallback_classify(self, title: str, content: str) -> dict:
        text = (title + " " + content).lower()
        category = "其他"
        keywords = {
            "政策法规": ["政策", "法规", "条例", "规定", "办法"],
            "技术文档": ["技术", "api", "代码", "开发", "架构", "系统"],
            "培训资料": ["培训", "教程", "学习", "课程", "教学"],
            "案例研究": ["案例", "实践", "经验", "总结"],
            "操作手册": ["操作", "手册", "指南", "步骤", "流程"],
            "研究报告": ["研究", "报告", "分析", "调研", "数据"],
            "会议纪要": ["会议", "纪要", "讨论", "决议"],
        }
        for cat, kws in keywords.items():
            if any(kw in text for kw in kws):
                category = cat
                break
        summary = content[:100].replace("\n", " ") + ("..." if len(content) > 100 else "")
        return {
            "category": category,
            "title": title,
            "summary": summary or "暂无摘要",
            "tags": [category],
        }

    async def chat(
        self,
        question: str,
        context_chunks: list[dict],
        history: list[dict] | None = None,
    ) -> str:
        if not self.client:
            return self._fallback_chat(question, context_chunks)

        if not context_chunks:
            messages = [
                {
                    "role": "system",
                    "content": (
                        "你是「共建智库」的智能助手。当前知识库中未检索到与用户问题相关的资料。"
                        "请诚实告知用户，并建议其上传相关文档或在知识库中搜索。"
                        "不要编造资料内容，不要虚构引用来源。"
                    ),
                },
                {"role": "user", "content": question},
            ]
            try:
                resp = await self.client.chat.completions.create(
                    model=LLM_MODEL,
                    messages=messages,
                    temperature=0.5,
                    max_tokens=800,
                )
                return resp.choices[0].message.content
            except Exception as e:
                logger.warning("LLM chat failed: %s", e)
                return self._fallback_chat(question, context_chunks)

        context = "\n\n".join(
            f"【{c.get('title', '文档')}】\n{c.get('content', c.get('snippet', ''))}"
            for c in context_chunks[:5]
        )
        system = (
            "你是「共建智库」的智能助手，基于用户上传的知识库资料回答问题。"
            "请优先使用提供的参考资料，引用时注明来源文档名称。"
            "如果资料中没有相关信息，请诚实说明并给出一般性建议。"
        )
        messages = [{"role": "system", "content": system}]
        if history:
            messages.extend(history[-6:])
        user_msg = f"参考资料：\n{context}\n\n用户问题：{question}" if context else question
        messages.append({"role": "user", "content": user_msg})

        try:
            resp = await self.client.chat.completions.create(
                model=LLM_MODEL,
                messages=messages,
                temperature=0.7,
                max_tokens=2000,
            )
            return resp.choices[0].message.content
        except Exception as e:
            logger.warning("LLM chat failed: %s", e)
            return self._fallback_chat(question, context_chunks)

    def _fallback_chat(self, question: str, context_chunks: list[dict]) -> str:
        if not context_chunks:
            return (
                "知识库中未找到与您问题相关的资料。\n\n"
                f"您的问题是：{question}\n\n"
                "建议：\n"
                "1. 确认是否已上传相关领域的文档\n"
                "2. 在「知识库」页面搜索关键词，确认资料是否存在\n"
                "3. 配置 LLM_API_KEY 后可获得更智能的问答体验"
            )
        top = context_chunks[0]
        relevance = top.get("relevance", 1.0)
        if relevance < 0.35:
            return (
                "知识库中未找到与您问题高度相关的资料，以下检索结果关联度较低，仅供参考。\n\n"
                f"您的问题是：{question}\n\n"
                "建议上传相关文档或配置 LLM_API_KEY 以获得更准确的回答。"
            )
        summary = top.get("summary") or top.get("snippet", "")[:300]
        return (
            f"根据知识库资料「{top.get('title', '未知')}」：\n\n"
            f"{summary}\n\n"
            "（当前为简易检索模式，配置 LLM_API_KEY 可获得更智能的归纳回答）"
        )

    async def generate_conversation_title(self, first_message: str) -> str:
        if not self.client:
            return first_message[:30] + ("..." if len(first_message) > 30 else "")
        try:
            resp = await self.client.chat.completions.create(
                model=LLM_MODEL,
                messages=[
                    {
                        "role": "user",
                        "content": f"为以下对话生成一个简短标题（不超过20字）：\n{first_message}",
                    }
                ],
                temperature=0.5,
                max_tokens=50,
            )
            return resp.choices[0].message.content.strip().strip('"')
        except Exception:
            return first_message[:30]


llm_service = LLMService()
