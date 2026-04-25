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

REM Check if .venv exists and is valid
set "VENV_OK=0"
if exist ".venv\Scripts\python.exe" set "VENV_OK=1"
if exist ".venv\bin\python.exe" set "VENV_OK=1"

if "%VENV_OK%"=="0" (
    echo [INFO] Creating virtual environment with uv...
    if exist ".venv" rd /s /q ".venv"
    uv venv
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to create virtual environment
        pause
        exit /b 1
    )
)

REM Double-check python.exe actually exists after creation
set "PYTHON_EXE="
if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=.venv\Scripts\python.exe"
if exist ".venv\bin\python.exe" set "PYTHON_EXE=.venv\bin\python.exe"

if "%PYTHON_EXE%"=="" (
    echo [WARN] Virtual environment exists but python.exe not found. Recreating...
    if exist ".venv" rd /s /q ".venv"
    uv venv
    if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=.venv\Scripts\python.exe"
    if exist ".venv\bin\python.exe" set "PYTHON_EXE=.venv\bin\python.exe"
)

if "%PYTHON_EXE%"=="" (
    echo [ERROR] Failed to create a valid virtual environment
    pause
    exit /b 1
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
