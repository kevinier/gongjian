# 共建智库

基于 Web 的共建共享式知识库平台，集成 **RAGFlow** 向量检索与 **小智 Agent** 语音对话能力。

## 功能特性

- **资料上传**：用户自行上传 PDF、Word、Markdown 等文档，丰富知识库
- **LLM 智能分类**：自动对文档进行分类、摘要和标签提取
- **知识检索**：对接 RAGFlow 向量检索（未配置时使用内置关键词检索）
- **智能问答**：基于知识库内容的 RAG 对话
- **语音对话**：浏览器语音识别 + WebSocket 实时问答（兼容小智 Agent 协议）
- **MCP 工具接口**：供小智 ESP32 设备通过 `search_knowledge` / `ask_knowledge` 调用
- **对话导出**：将对话内容导出为 Markdown 文件下载

## 快速启动

```bash
# 1. 复制环境配置
cp .env.example .env

# 2. 编辑 .env，配置 LLM API Key（可选但推荐）
# LLM_API_KEY=sk-xxx

# 3. Docker 启动
docker compose build
docker compose up -d

# 4. 访问
# http://localhost:8010
```

## 端口说明

| 服务 | 端口 | 说明 |
|------|------|------|
| 共建智库 Web | 8010 | 主应用 |
| MySQL | 3308 | 应用数据库 |
| RAGFlow | 9380/8080 | 可选，需 `--profile ragflow` |

## RAGFlow 集成（可选）

RAGFlow 需要 16GB+ 内存。启用方式：

```bash
# 1. 在 RAGFlow 管理界面获取 API Key
# 2. 配置 .env
# RAGFLOW_BASE_URL=http://ragflow:9380
# RAGFLOW_API_KEY=ragflow-xxx

# 3. 启动 RAGFlow 服务
docker compose --profile ragflow up -d
```

未配置 RAGFlow 时，系统自动使用内置关键词检索 + LLM 回答。

## 小智 Agent 集成

### Web 语音对话

直接在「语音对话」页面使用浏览器麦克风即可，无需额外硬件。

### ESP32 设备 + 小智服务端

1. 部署 [xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server)
2. 在小智管理后台配置知识库 Provider 指向 RAGFlow
3. 配置 `.env` 中的 `XIAOZHI_SERVER_URL` 和 `XIAOZHI_AGENT_ID`

### MCP 工具接口

小智 Agent 可通过以下接口调用知识库：

```bash
# 获取 MCP 清单
GET /api/mcp/manifest

# 调用搜索工具
POST /api/mcp/tools/call
{"name": "search_knowledge", "arguments": {"query": "政策法规"}}

# 调用问答工具
POST /api/mcp/tools/call
{"name": "ask_knowledge", "arguments": {"question": "最新的培训要求是什么？"}}
```

## OCR 扫描版文档

系统自动检测正文质量，对扫描版 PDF / 图片自动启用 Tesseract OCR（中英文）。

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `OCR_ENABLED` | true | 是否启用 OCR |
| `OCR_LANG` | chi_sim+eng | 识别语言 |
| `OCR_MAX_PAGES` | 8 | 每份 PDF 最多识别页数 |
| `OCR_DPI` | 150 | 渲染分辨率（越高越慢） |

手动触发 OCR 重新处理：

```bash
curl -X POST http://localhost:8010/api/documents/reprocess-ocr
```

## 常用命令

```bash
docker compose logs -f app    # 查看应用日志
docker compose restart app    # 重启应用
docker compose down           # 停止所有服务
```

## 技术栈

- **后端**：Python 3.12 + FastAPI + SQLAlchemy
- **数据库**：MySQL 8
- **检索**：RAGFlow（可选）+ 内置关键词检索
- **LLM**：OpenAI 兼容 API
- **前端**：原生 HTML/CSS/JS
- **部署**：Docker Compose
