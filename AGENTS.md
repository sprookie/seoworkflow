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

# Run backend server (development)
uvicorn backend_server:app --reload --host 0.0.0.0 --port 8001

# Run LangGraph server (development)
langgraph dev --host 0.0.0.0 --port 8123

# Database migrations
alembic upgrade head
alembic revision --autogenerate -m "description"

# No formal test suite currently - manual testing via API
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
    current_org: Organization = Depends(get_current_org),
    db: Session = Depends(get_db),
):
    # All authenticated endpoints require user + org
```

**S3 Image Storage:**
```python
# Always use S3 for image storage (not local filesystem)
client = _get_s3_client()
key = _s3_key_for_generated(org.id, filename)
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
