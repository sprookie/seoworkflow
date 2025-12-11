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
    *   Runs on port `8000`.
    *   FastAPI service.
    *   **Modules**:
        *   `Auth`: JWT Login/Register.
        *   `Image`: Upload, Generation (Gemini), Gallery.
        *   `Threads`: Task state persistence and management.
    *   **Database**: SQLite (`seoworkflow.db`).

3.  **LangGraph API** (`seoworkflow/`):
    *   Runs on port `8123`.
    *   Manages the AI content generation state machine.

## 📦 Deployment (Docker)

To deploy to a server:

1.  Copy the entire project folder to the server.
2.  Ensure `.env` is configured.
3.  Run:
    ```bash
    docker-compose up -d
    ```

## 🔧 Troubleshooting

*   **Registration 404/500 Error**: Ensure you have restarted `backend_server.py` after the latest updates. The database tables are created automatically on startup.
*   **'npm' is not recognized**: Ensure Node.js is installed and added to your PATH. Restart your terminal after installing.
*   **'langgraph' is not recognized**: Ensure you are running it inside the activated virtual environment (`.venv\Scripts\activate`).
