@echo off
chcp 65001 >nul
echo ==========================================
echo  Hackathon Agent Windows Client
echo ==========================================
echo.

REM Check if uv is installed
where uv >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] uv not found. Please install uv first:
    echo   powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
    pause
    exit /b 1
)

REM Check if .venv exists, if not create it
if not exist ".venv" (
    echo [INFO] Creating virtual environment with uv...
    uv venv
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to create virtual environment
        pause
        exit /b 1
    )
)

REM Install dependencies
echo [INFO] Installing dependencies...
uv pip install -e .
if %errorlevel% neq 0 (
    echo [ERROR] Failed to install dependencies
    pause
    exit /b 1
)

REM Start the client
echo [INFO] Starting Hackathon Agent Client...
echo.
uv run python src/main.py

pause
