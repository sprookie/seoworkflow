# Agent Guidelines for SEO Workflow Codebase

This document provides build commands, code style guidelines, and architectural patterns for AI coding agents working in this repository.

---

## Build & Development Commands

### Docker (Production)
```bash
# Build all services
sudo docker-compose -f docker-compose.prod.yml build

# Build specific service
sudo docker-compose -f docker-compose.prod.yml build langgraph
sudo docker-compose -f docker-compose.prod.yml build backend
sudo docker-compose -f docker-compose.prod.yml build frontend

# Start all services
sudo docker-compose -f docker-compose.prod.yml up -d

# View logs
sudo docker-compose -f docker-compose.prod.yml logs -f [service_name]

# Check service status
sudo docker-compose -f docker-compose.prod.yml ps
```

### Backend (FastAPI + LangGraph)
```bash
# Install dependencies
pip install -r requirements.txt

# Run backend server (development; AGENT_RUNNER_MODE=inprocess)
uvicorn backend_server:app --reload --host 0.0.0.0 --port 8001

# Database migrations
alembic upgrade head
alembic revision --autogenerate -m "description"

# Test suite
pytest tests/ -q
```

### Frontend (React + TypeScript + Vite)
```bash
cd frontend

# Install dependencies
npm install

# Development server
npm run dev

# Build for production
npm run build

# Lint
npm run lint

# Preview production build
npm run preview
```

---

## Architecture Overview

**Stack:**
- **Backend:** FastAPI (Python 3.11+) with SQLAlchemy ORM
- **Workflow Engine:** LangGraph for orchestrating SEO content generation
- **Frontend:** React 18 + TypeScript + Vite + Tailwind CSS
- **Database:** PostgreSQL
- **Queue:** Redis + RQ for background tasks
- **Storage:** AWS S3 for images
- **Reverse Proxy:** Caddy

**Key Services:**
- `backend` - FastAPI REST API (port 8001)
- `langgraph` - LangGraph workflow server (port 8123)
- `frontend` - Nginx-served React SPA (port 80 via Caddy)
- `worker` - RQ workers for async publishing (2 replicas)
- `postgres` - Database (port 5432, internal only)
- `redis` - Queue + cache (port 6379, internal only)

### Layered Architecture and Entry Points

The core request path is `frontend -> backend -> langgraph server` for SEO blog generation. In practice the repository has one frontend, one unified FastAPI backend, and multiple execution engines behind it.

**Frontend entry:**
- `frontend/src/App.tsx` is the main UI shell and route switch.
- Main pages are:
  - `frontend/src/pages/AgentChatPage.tsx` - unified content agent chat (SEO writing + social media + HITL)
  - `frontend/src/pages/ImageStudioPage.tsx` - Image Studio
  - `frontend/src/pages/SocialAgentPage.tsx` - Social media agent
  - `frontend/src/pages/SocialCalendarPage.tsx` - social post calendar/editor
  - `frontend/src/pages/SettingsPage.tsx` - auth connections and brand settings

**Backend entry:**
- `backend_server.py` creates the FastAPI app, applies CORS, runs Alembic upgrade on boot, and mounts the shared API router.
- `backend/__init__.py` aggregates routers from `auth`, `brand_profiles`, `articles`, `threads`, `images`, `social`, `social_agent`, `materials`, `agent_gateway`, `social_dashboard`.

**LangGraph entry:**
- `langgraph.json` maps graph id `content_agent` to `agent/graph.py:agent`.
- `agent/graph.py` builds one DeepAgent orchestrator with two isolated subagents declared in `agent/subagents.py` (`seo-writer`, `social-media`).
- `agent/backends.py` configures `CompositeBackend` (`StoreBackend` per-user namespace + read-only skill mounts) and `FilesystemPermission`.
- `skills/seo_writing/SKILL.md` and `skills/social_media/SKILL.md` are versioned, read-only skill specs.

### Feature-to-Layer Mapping

**1. SEO Blog & Social Media**
- Frontend entry: `frontend/src/pages/AgentChatPage.tsx`
- Backend APIs: `backend/agent_gateway.py` (`/api/agent/*`), `backend/articles.py`, `backend/materials.py`
- Agent implementation: `agent/graph.py`, `agent/subagents.py`, `agent/tools.py`
- Flow:
  1. Frontend creates or loads a thread (`POST /api/agent/threads`)
  2. Frontend streams a turn with SSE (`POST /api/agent/threads/{id}/stream`); gateway forces `context={"user_id": jwt user.id}`
  3. Main agent delegates to `seo-writer` or `social-media` via native `task` tool
  4. HITL interrupts are resumed via `POST /api/agent/threads/{id}/resume` with `Command(resume=...)`
  5. Articles can be downloaded as Markdown from `/api/articles/{id}/export`

**2. Image Studio**
- Frontend entry: `frontend/src/pages/ImageStudioPage.tsx`
- Backend APIs: `backend/images.py`
- Image generation utility: `seoworkflow/utils/image_gen.py`
- This feature does **not** use LangGraph. The backend directly handles upload, generate, gallery, delete, and image serving.

**3. Social Media Agent**
- Frontend entry: `frontend/src/pages/SocialAgentPage.tsx`
- Calendar/editor entry: `frontend/src/pages/SocialCalendarPage.tsx`
- Backend APIs: `backend/social_agent.py` and `backend/social.py`
- Persistence: `backend/db/models.py` models `SocialCampaign` and `ScheduledPost`
- This feature does **not** use LangGraph. It uses `deepagents.create_deep_agent` plus tools under `backend/tools/` and skill packs under `skills/`.

### Important Routing Notes

- SEO workflow frontend calls backend endpoints such as `/api/images/api/threads` and `/api/images/workflow/*`.
- Image Studio frontend calls `/api/images/upload`, `/api/images/generate`, `/api/images/api/gallery`, `/api/images/delete`, and `/api/images/image/{filename}`.
- Social agent frontend calls `/api/social/campaigns*`, `/api/social/posts*`, and auth-related social endpoints.
- The backend is not a thin proxy. It owns auth, organization scoping, DB persistence, S3 integration, queue jobs, and orchestration of LangGraph/deep agent execution.

---

## Code Style Guidelines

### Python (Backend + LangGraph Nodes)

**Imports:**
```python
# Standard library first
import json
import asyncio
from typing import Any, Dict, List, Optional

# Third-party second
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

# Local modules last
from backend.auth import get_current_user
from backend.db.models import User, Organization
from seoworkflow.state import BlogState
```

**Formatting:**
- Use 4 spaces for indentation
- Max line length: ~120 characters (not strictly enforced)
- Use double quotes for strings
- Add docstrings to all public functions/classes

**Types:**
- Always use type hints: `def func(x: int, y: str) -> Dict[str, Any]:`
- Use `Optional[T]` for nullable values
- Use `Dict`, `List`, `Any` from `typing` module

**Naming:**
- Functions/variables: `snake_case`
- Classes: `PascalCase`
- Constants: `UPPER_SNAKE_CASE`
- Private methods: `_leading_underscore`

**Error Handling:**
```python
# FastAPI endpoints
raise HTTPException(status_code=404, detail="Not found")

# LangGraph nodes - print errors, return error logs
try:
    result = await some_operation()
except Exception as e:
    print(f"[ERROR] Operation failed: {e}")
    return {"logs": [f"Error: {str(e)}"]}
```

**Async:**
- Use `async def` for all I/O operations
- Use `await asyncio.to_thread()` for blocking calls in async context (LangGraph nodes)
- Never use synchronous file I/O (`open()`, `os.makedirs()`) in LangGraph nodes - use `asyncio.to_thread()`

---

### TypeScript (Frontend)

**Imports:**
```typescript
// React first
import React, { useState, useEffect } from 'react';

// Third-party libraries
import axios from 'axios';
import { CheckCircle, AlertCircle } from 'lucide-react';

// Local components/utilities
import { MarkdownEditor } from '@/components/MarkdownEditor';
```

**Formatting:**
- Use 2 spaces for indentation
- Semicolons optional but preferred for consistency
- Use single quotes for strings
- Tailwind CSS classes inline: `className="..."`

**Types:**
- Prefer `interface` over `type` for object shapes
- Use `any` sparingly - type everything possible
- Component props: define explicit interfaces

**Naming:**
- Components: `PascalCase` (e.g., `WorkflowPage.tsx`)
- Functions/variables: `camelCase`
- Handlers: `handle` prefix (e.g., `handleSubmit`)
- Boolean flags: `is`/`has` prefix (e.g., `isLoading`)

**State Management:**
- Use `useState` for local state
- Use `useEffect` for side effects with proper cleanup
- Avoid prop drilling - consider context for deeply nested state

---

## LangGraph Workflow Patterns

**Human-in-the-Loop Interrupts:**
```python
from langgraph.types import interrupt

# Interrupt for user input
resp = interrupt({
    "type": "user_revision",  # Must have a type for frontend routing
    "current_draft": draft,
    "msg": "User-facing message"
})

# Extract resume data
user_input = resp.get("user_revision_prompt") if isinstance(resp, dict) else None
```

**State Updates:**
```python
# Always return dict updates, never mutate state directly
return {
    "draft_v3": updated_draft,
    "logs": ["n9b_用户修改(已应用)"]
}
```

**Auto Mode Checks:**
```python
# Skip human interaction in auto_mode
if state.get("auto_mode", False):
    return {"draft_v3": draft, "logs": ["Skipped user review"]}
```

---

## Backend API Patterns

**Authentication:**
```python
@router.post("/endpoint")
async def endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # All authenticated endpoints are user-scoped (user_id NOT NULL), organization has been removed
```

**S3 Image Storage:**
```python
# Always use S3 for image storage (not local filesystem)
client = _get_s3_client()
key = _s3_key_for_generated(current_user.id, filename)
await asyncio.to_thread(upload_to_s3, client, file, key)
```

**Resume Workflow:**
```python
# Backend resume sends data to LangGraph
resume_input = {"user_revision_prompt": req.user_revision_prompt}
run = await lg_client.runs.create(
    thread_id=req.thread_id,
    assistant_id=assistant_id,
    command={"resume": resume_input}
)
```

---

## Common Pitfalls

1. **LangGraph Blocking I/O:** Never use `os.makedirs()`, `open()` directly in nodes - use `asyncio.to_thread()`
2. **S3 vs Local Storage:** Always upload to S3, not local `generated_images/` directory
3. **Resume Race Conditions:** Stop SSE stream BEFORE sending resume POST, wait 2s before restarting
4. **Empty User Input:** Check if user input is empty/None before calling LLM - skip if not needed
5. **Docker Cache:** Use `docker-compose build --no-cache` if source code changes don't appear

---

## Testing Notes

- No formal test suite currently exists
- Manual testing via API endpoints and frontend UI
- Use Docker logs for debugging: `docker-compose -f docker-compose.prod.yml logs -f [service]`
- Check LangGraph state: `GET /api/images/workflow/state/{thread_id}`

---

## Environment Variables

Key variables in `.env`:
```bash
OPENROUTER_API_KEY=sk-...        # For LLM calls
AWS_ACCESS_KEY_ID=...            # For S3 storage
AWS_SECRET_ACCESS_KEY=...
S3_BUCKET=seoworkflow-prod-images
POSTGRES_PASSWORD=...
SECRET_KEY=...                    # JWT signing
BACKEND_URL=http://backend:8001  # For LangGraph→Backend calls
```
