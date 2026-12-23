# SEO Workflow & Content Agent（v3 · 原生 DeepAgents 重构版）

用户级多租户的内容营销平台：统一 DeepAgent 主编排 + 两个专业子代理（`seo-writer` 长文写作、`social-media` 社媒排期）+ 图片工作台 + 生产级调度发布。

## 架构

```
浏览器 ──HTTPS──▶ Caddy ──▶ FastAPI 网关（校验 JWT type=access，强制注入 user_id）
                              ├─ Postgres：业务表 + agent_runs + Alembic 迁移
                              ├─ Redis：RQ 队列 + SET NX PX 短租约
                              ├─ LangGraph Server（仅内网 8000，x-api-key 保护）
                              │    └─ content_agent（主 Agent + seo-writer / social-media 双 subagent）
                              ├─ StoreBackend(rt.context.user_id) 用户级文件命名空间
                              └─ RQ Worker ×N（发布）+ scheduler（到期排期领取）
```

关键设计：
- **用户级隔离**：`user_id NOT NULL` 贯穿所有业务表；Agent 工具从 `ToolRuntime` 读取服务端注入的 `user_id`，绝不信任 LLM 传入；跨用户 thread/run/campaign/post/article 一律 404。
- **双 subagent**：`seo-writer` 只挂写作工具与 `/skills/seo-writing/`，`social-media` 只挂社媒工具与 `/skills/social-media/`；默认 `general-purpose` subagent 已通过 `HarnessProfile` 关闭。
- **原生能力替代自研补丁**：`StoreBackend` + `CompositeBackend` + `FilesystemPermission` 替代 `_tenant_*` 目录与 `rmtree`；`interrupt_on` + HITL + `Command(resume=...)` 替代 10 秒中断抑制窗口；`agent_runs` + Redis 租约 + 原生 run cancel 替代 `_THREAD_*` / `_CAMPAIGN_*` 进程内字典。
- **Markdown 导出**：文章存 `articles` 表，前端或 `GET /api/articles/{id}/export` 下载带 YAML frontmatter 的 `.md` 文件。

## 本地运行

```bash
cp .env.example .env          # 填写 SECRET_KEY / INTERNAL_SERVICE_TOKEN / TOKEN_ENCRYPTION_KEY / OPENROUTER_API_KEY
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.dev.txt
alembic upgrade head
uvicorn backend_server:app --reload --host 0.0.0.0 --port 8001
cd frontend && npm install && npm run dev
```

本地默认 `AGENT_RUNNER_MODE=inprocess`，Agent 在 FastAPI 进程内直接运行编译后的 `content_agent` 图，无需单独启动 LangGraph 服务。

## 生产部署

```bash
# 复制 .env.example 并填写所有必填密钥（含 LANGGRAPH_API_KEY、POSTGRES_PASSWORD）
docker compose -f docker-compose.prod.yml up -d --build
```

生产模式（`AGENT_RUNNER_MODE=langgraph`）：FastAPI 只做鉴权网关，Agent 运行在官方 `langchain/langgraph-api` Server 容器（内网 + `POSTGRES_URI`/`REDIS_URI`/`LANGGRAPH_API_KEY`），状态落 Postgres；`scheduler` 用 `FOR UPDATE SKIP LOCKED` 领取到期帖子，`worker` 执行真实发布（含 token 刷新与 RQ 重试）。仅 Caddy 暴露 80/443。

## 测试

```bash
pytest tests/ -q
```

28 个测试覆盖：凭证与密钥安全、跨用户 403/404、Alembic 升降级回填、ToolRuntime 身份隔离、双 subagent 工具/Skill 边界、StoreBackend 命名空间隔离、HITL 中断与审批恢复、租约互斥、素材 zip-slip 防护、排期领取与过期租约回收、生产配置校验。
