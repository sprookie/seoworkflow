@echo off
setlocal enabledelayedexpansion

echo ===================================================
echo   SEO Workflow & Image Studio - Setup & Start
echo ===================================================

:: 1. Check Python Environment
echo.
echo [1/4] Checking Python Environment...
if not exist ".venv" (
    echo    Creating virtual environment...
    python -m venv .venv
)
call .venv\Scripts\activate.bat
echo    Installing Python dependencies...
pip install -r requirements.txt > nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo    Error installing python dependencies.
    pause
    exit /b 1
)
echo    Python dependencies ready.

:: 2. Check Node.js Environment
echo.
echo [2/4] Checking Node.js Environment...
cd frontend
if not exist "node_modules" (
    echo    Installing Node.js dependencies (this may take a while)...
    call npm install
    if %ERRORLEVEL% NEQ 0 (
        echo    Error installing node dependencies. Please check if Node.js is installed.
        cd ..
        pause
        exit /b 1
    )
)
cd ..
echo    Node.js dependencies ready.

:: 3. Start Backend Services
echo.
echo [3/4] Starting Backend Services...
start "FastAPI Image Backend" cmd /k "call .venv\Scripts\activate.bat && python backend_server.py"
start "LangGraph API" cmd /k "call .venv\Scripts\activate.bat && langgraph dev --allow-blocking"

:: 4. Start Frontend
echo.
echo [4/4] Starting Frontend...
cd frontend
start "React Frontend" cmd /k "npm run dev"

echo.
echo ===================================================
echo   All services starting!
echo   Frontend: http://localhost:5173
echo   Image Backend: http://localhost:8001
echo   LangGraph API: http://localhost:8123
echo ===================================================
pause
