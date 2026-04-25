# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Hackathon Agent is a natural language-driven Linux server management system. It consists of:

- **Server** (`server/`): FastAPI backend with AI-powered tool calling (Moonshot/Kimi), WebSocket real-time chat, risk-aware command execution, and multi-step task orchestration.
- **Clients**: Cross-platform tkinter GUI clients for Linux (`client_linux/`) and Windows (`client_windows/`).

The server runs inside a Docker container and exposes HTTP + WebSocket APIs. Clients connect remotely to manage the server via natural language.

## Common Commands

### Server Development

```bash
# Run server locally (requires .env with MOONSHOT_API_KEY)
cd server
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Run with virtual environment
cd server
source .venv/bin/activate
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Docker Deployment

```bash
# Build and run (from repo root)
docker build -t hackathon-agent:latest .
docker run -d --name hackathon-agent -p 8000:8000 \
  -e MOONSHOT_API_KEY=<key> \
  -e MOONSHOT_BASE_URL=https://api.moonshot.cn/v1 \
  hackathon-agent:latest

# The Dockerfile copies server/app and server/hackathon.db into /app in the container.
# .env is NOT copied into the image; API keys must be passed via -e flags.
```

### Testing

```bash
# Run all test suites (server must be running on localhost:8000)
cd server
PYTHONPATH=/home/ubuntu/claude_home/hackathon_agent/server:$PYTHONPATH \
  python ../tests/run_tests.py

# Run a specific suite
PYTHONPATH=/home/ubuntu/claude_home/hackathon_agent/server:$PYTHONPATH \
  python ../tests/run_tests.py --suite basic

# Auto-start server for isolated testing
PYTHONPATH=/home/ubuntu/claude_home/hackathon_agent/server:$PYTHONPATH \
  python ../tests/run_tests.py --auto-start
```

Available suites: `basic`, `env`, `websocket`, `confirm`, `task`, `all`.

### Client Development

**Linux client:**
```bash
cd client_linux
uv venv
uv pip install -e .
uv run python src/main.py
```

**Windows client:**
```bash
cd client_windows
uv venv
uv pip install -e .
uv run python src/main.py
# Or double-click start.bat
```

## Architecture

### Server Layering

```
routers/          HTTP endpoints + WebSocket handler
  api.py          /api/execute (AI tool-calling), /api/tasks/*, /disk, /processes, etc.
  websocket.py    /ws/chat (real-time chat, confirmation flows, streaming)
  auth.py         JWT auth, auto-registration

services/         Business logic
  ai_client.py    Moonshot API client with tool-calling, conversation history, explain_result
  executor.py     Safe system command execution (df, ps, lsof, find, useradd, userdel)
  safety_monitor.py  Risk classification (low/medium/high/critical), environment-aware adjustment
  dialogue_manager.py  Multi-turn context persistence to SQLite
  task_orchestrator.py  Multi-step task decomposition, execution, caching, adaptive learning

models/           SQLAlchemy async models
  database.py     Async SQLite engine (aiosqlite)
  user.py, command.py, session.py, message.py, task.py, risk_event.py
```

### Key Design Patterns

**AI Tool-Calling Flow** (`api.py` execute_command):
1. User sends natural language command
2. `ai_client.process_with_tools()` sends message + tool definitions to Moonshot API
3. AI returns either `tool_calls` or `chat` response
4. If `tool_calls`: safety monitor analyzes risk -> execute via `command_executor.dispatch_tool()` -> AI explains result
5. Result returned as structured JSON with `success`, `message`, `data`, `risk_level`, `requires_confirmation`

**Session Stability**: HTTP API uses stable per-user session IDs (`f"http_{user.id}_session"`) so multi-turn requests share context. WebSocket uses `f"{username}-{platform}"`.

**Forced Tool Calls**: User management commands ("创建用户 xxx", "删除用户 xxx") are regex-matched and bypass AI tool-calling to ensure execution despite model-level safety alignment that may refuse.

**Risk Cascade**:
- `critical` -> blocked immediately
- `high`/`medium` -> requires user confirmation (popup for HTTP, WebSocket confirm message for WS)
- Environment-aware adjustment: disk usage >90% raises risk level; >95% or load >20 blocks execution

**WebSocket Message Types** (client -> server -> client):
- `typing` -> `stream` / `stream_end` -> `command_result` / `command_blocked` / `command_confirmation`
- History is loaded on connect via `dialogue_manager.get_session_messages()`

**Task Orchestration**:
- Tasks decomposed into steps via `task_orchestrator.decompose_task()` (rule-based)
- Steps executed sequentially with progress tracking
- Results cached by task signature (5-minute TTL)
- Pattern history tracks command success rates for adaptive warnings

### Client Architecture

Both Linux and Windows clients share the same structure:

```
main.py           App lifecycle: login -> chat UI -> WebSocket -> tray
login_window.py   Server URL, username, password (auto-register on server)
chat_window.py    tkinter bubble UI with markdown, image paste, theme toggle
client.py         HTTPClient (REST API) + WSClient (WebSocket with async loop)
tray_bot.py       System tray icon
```

**Threading Model**: `asyncio` event loop runs in a daemon thread. UI callbacks schedule async operations via `asyncio.run_coroutine_threadsafe()`. WebSocket messages are queued and drained on the tkinter main thread via `root.after()`.

**Image Paste**: Supports Ctrl+V paste of screenshots. Linux uses `xclip` target `image/png`; Windows uses PIL `ImageGrab.grabclipboard()`. Images are base64-encoded and sent via WebSocket.

## Configuration

Server config lives in `server/.env`:
- `MOONSHOT_API_KEY` / `MOONSHOT_BASE_URL` — AI provider
- `JWT_SECRET_KEY` / `JWT_ALGORITHM` — Auth
- `DATABASE_URL` — Async SQLite path
- `HOST` / `PORT` — Server bind

`server/app/config.py` loads these via `pydantic-settings` with `.env` file support.

## Important Notes

- The server uses **async SQLite** (`aiosqlite`) with SQLAlchemy 2.0 async patterns. All DB operations must use `AsyncSession`.
- `command_executor` runs blocking subprocess calls via `asyncio.to_thread()` in the WebSocket handler.
- AI conversation history in `ai_client.conversations` is in-memory (per-process). Docker containers with multiple workers do NOT share session state — use a single worker or externalize sessions.
- The `explain_result` method builds a fresh prompt with truncated command output and recent conversation context. It does NOT use the tool-calling conversation history directly.
- Client login windows: `login_window.root.destroy()` on Linux, `.withdraw()` on Windows (platform-specific root window behavior).
- 桌面位置是~/桌面
