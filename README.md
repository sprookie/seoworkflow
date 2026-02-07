# SEO Workflow & Image Studio (v2.0)

An integrated AI platform for SEO content generation and advanced image processing, featuring multi-user support, persistent task management, and a unified workflow interface.

## 🚀 Quick Start (Windows)

Simply double-click **`start_app.bat`** in the project root. 

This script will automatically:
1.  Create/Activate Python virtual environment.
2.  Install Python dependencies (FastAPI, LangGraph, SQLAlchemy, etc.).
3.  Install Node.js dependencies (Frontend).
4.  Launch all 3 required services in separate terminal windows.

**Initial Access:**
*   Open `http://localhost:5173`.
*   You will be redirected to the **Login** page.
*   Click **"Register"** to create a new local account.

---

## 🛠️ Manual Installation & Running

### Prerequisites
*   **Python 3.10+**
*   **Node.js 18+**
*   **Docker** (Optional, for containerized deployment)

### 1. Environment Setup

Create a `.env` file in the root directory:
```ini
GOOGLE_API_KEY=your_api_key_here
```

### 2. Backend Services

**Option A: Local Python**
```bash
# Create and activate venv
python -m venv .venv
.venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Start Image Backend & Auth Service (Terminal 1)
python backend_server.py

# Start LangGraph API (Terminal 2)
langgraph dev
```

**Option B: Docker**
```bash
docker-compose up --build
```

### 3. Frontend Application

```bash
cd frontend
npm install
npm run dev
```

---

## 🌟 Key Features

### 1. User Management & Auth
*   **Secure Registration/Login**: JWT-based authentication.
*   **Data Isolation**: Each user has their own private gallery and task history.
*   **Persistence**: All data stored in a local SQLite database (`seoworkflow.db`).

### 2. SEO Workflow
*   **Multi-Threading**: Create and manage multiple content generation tasks simultaneously (Limit: 3 active tasks/user).
*   **Real-time Monitoring**: Live execution logs streaming from the LangGraph backend.
*   **Result Persistence**: View final articles and associated assets even after refreshing the page.

### 3. Image Studio
*   **Personal Gallery**: Automatically saves all generated images.
*   **Iterative Editing**: Select any image from your history as a base for further AI modifications.

---

## 🏗️ Architecture

The system consists of three main components:

1.  **React Frontend** (`/frontend`):
    *   Runs on port `5173`.
    *   Provides UI for SEO Workflow and Image Studio.
    *   Proxies API requests to backends.

2.  **Unified Backend** (`backend_server.py`):
    *   Runs on port `8001`.
    *   FastAPI service.
    *   **Modules**:
        *   `Auth`: JWT Login/Register.
        *   `Image`: Upload, Generation (Gemini), Gallery.
        *   `Threads`: Task state persistence and management.
    *   **Database**: SQLite (`seoworkflow.db`).

3.  **LangGraph API** (`seoworkflow/`):
    *   Runs on port `8123`.
    *   Manages the AI content generation state machine.

## 📦 Deployment

### 开发环境 (Docker)

```bash
# 使用开发配置启动
docker-compose up -d
```

### 生产环境部署

生产环境使用独立的配置文件，具有以下优化：
- **服务拆分**：Backend 与 LangGraph 独立容器，便于扩容与故障隔离
- **静态托管**：前端使用 Nginx 托管静态文件，性能更优
- **网络隔离**：Redis/PostgreSQL 不对外暴露端口
- **健康检查**：所有服务配置健康检查与自动恢复
- **资源限制**：配置内存限制防止 OOM

#### 1. 环境配置

```bash
# 复制环境变量模板
cp .env.example .env

# 编辑 .env 填写必要配置
# 必须设置: SECRET_KEY, GOOGLE_API_KEY, CORS_ORIGINS
# 推荐设置: POSTGRES_PASSWORD (生产环境请使用强密码)
```

#### 2. 启动服务

```bash
# 构建并启动生产环境
docker-compose -f docker-compose.prod.yml up -d --build

# 查看服务状态
docker-compose -f docker-compose.prod.yml ps

# 查看日志
docker-compose -f docker-compose.prod.yml logs -f
```

#### 3. 健康检查

```bash
# 检查后端服务
curl http://localhost:8001/healthz

# 检查前端 (通过 Caddy)
curl -I https://your-domain.com
```

#### 4. 服务管理

```bash
# 重启单个服务
docker-compose -f docker-compose.prod.yml restart backend

# 扩容 Worker
docker-compose -f docker-compose.prod.yml up -d --scale worker=3

# 停止所有服务
docker-compose -f docker-compose.prod.yml down

# 清理数据卷 (谨慎操作)
docker-compose -f docker-compose.prod.yml down -v
```

#### 5. 生产环境文件说明

| 文件 | 说明 |
|------|------|
| `docker-compose.prod.yml` | 生产环境编排配置 |
| `Dockerfile.backend.prod` | 后端生产镜像 (不挂载源码) |
| `Dockerfile.langgraph` | LangGraph 独立镜像 |
| `frontend/Dockerfile.prod` | 前端 Nginx 静态托管镜像 |
| `frontend/nginx.conf` | Nginx 配置 |
| `Caddyfile.prod` | 生产环境 Caddy 反代配置 |
| `.env.example` | 环境变量模板 |

#### 6. 安全建议

- **SECRET_KEY**: 使用 `python -c "import secrets; print(secrets.token_hex(32))"` 生成
- **POSTGRES_PASSWORD**: 生产环境使用强密码
- **CORS_ORIGINS**: 仅允许实际域名
- **防火墙**: 仅开放 80/443 端口
- **HTTPS**: Caddy 自动配置 Let's Encrypt 证书

## 🔧 Troubleshooting

*   **Registration 404/500 Error**: Ensure you have restarted `backend_server.py` after the latest updates. The database tables are created automatically on startup.
*   **'npm' is not recognized**: Ensure Node.js is installed and added to your PATH. Restart your terminal after installing.
*   **'langgraph' is not recognized**: Ensure you are running it inside the activated virtual environment (`.venv\Scripts\activate`).
