from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from typing import Dict, Optional, Any
import asyncio
import json
import re
import uuid
from datetime import datetime
from app.services.ai_client import ai_client, SYSTEM_PROMPT_WITH_TOOLS, TOOLS, _get_env_context
from app.services.safety_monitor import safety_monitor
from app.services.executor import command_executor
from app.services.dialogue_manager import dialogue_manager
from app.routers.auth import get_user_from_token
from app.models.database import AsyncSessionLocal
from app.models.command import Command

router = APIRouter()


class ConnectionManager:
    """Manage WebSocket connections"""

    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.user_sessions: Dict[str, int] = {}  # websocket_id -> user_id
        # Proactive environment monitoring state
        self._last_env_state: Dict[str, Dict[str, Any]] = {}  # session_id -> env metrics
        self._monitor_task: Optional[asyncio.Task] = None

    async def connect(self, websocket: WebSocket, session_id: str, user_id: int):
        await websocket.accept()
        self.active_connections[session_id] = websocket
        self.user_sessions[session_id] = user_id
        # Start proactive monitoring if not already running
        if self._monitor_task is None or self._monitor_task.done():
            self._monitor_task = asyncio.create_task(self._env_monitor_loop())

    def disconnect(self, session_id: str):
        if session_id in self.active_connections:
            del self.active_connections[session_id]
        if session_id in self.user_sessions:
            del self.user_sessions[session_id]
        if session_id in self._last_env_state:
            del self._last_env_state[session_id]

    async def send_message(self, session_id: str, message: dict):
        if session_id in self.active_connections:
            try:
                await self.active_connections[session_id].send_json(message)
            except Exception:
                # Client disconnected, clean up
                self.disconnect(session_id)

    async def broadcast(self, message: dict):
        for connection in self.active_connections.values():
            await connection.send_json(message)

    async def _env_monitor_loop(self):
        """Background loop that periodically checks environment and pushes alerts."""
        import time
        while True:
            await asyncio.sleep(30)  # Check every 30 seconds
            if not self.active_connections:
                continue
            try:
                # Get current environment metrics
                disk_pct = 0
                load_val = 0.0
                try:
                    import subprocess
                    result = subprocess.run(["df", "-h", "/"], capture_output=True, text=True, timeout=5)
                    lines = result.stdout.strip().split("\n")
                    if len(lines) >= 2:
                        parts = lines[1].split()
                        if len(parts) >= 5:
                            pct_str = parts[4].replace("%", "")
                            disk_pct = int(pct_str) if pct_str.isdigit() else 0
                except Exception:
                    pass

                try:
                    with open("/proc/loadavg", "r") as f:
                        load_val = float(f.read().strip().split()[0])
                except Exception:
                    pass

                for session_id in list(self.active_connections.keys()):
                    last = self._last_env_state.get(session_id, {})
                    alerts = []

                    # Disk alert thresholds
                    last_disk = last.get("disk_pct", 0)
                    if disk_pct >= 95 and last_disk < 95:
                        alerts.append(f"⚠️ 磁盘使用率已达 {disk_pct}%，建议立即清理空间！")
                    elif disk_pct >= 90 and last_disk < 90:
                        alerts.append(f"⚠️ 磁盘使用率已达 {disk_pct}%，建议关注空间使用。")

                    # Load alert thresholds
                    last_load = last.get("load", 0.0)
                    if load_val >= 10 and last_load < 10:
                        alerts.append(f"⚠️ 系统负载过高 ({load_val})，建议检查资源占用。")

                    if alerts:
                        await self.send_message(session_id, {
                            "type": "system",
                            "content": "\n".join(alerts),
                            "timestamp": datetime.utcnow().isoformat()
                        })

                    self._last_env_state[session_id] = {
                        "disk_pct": disk_pct,
                        "load": load_val,
                        "timestamp": time.time()
                    }
            except Exception:
                pass


manager = ConnectionManager()


async def _persist_ws_command(
    user_id: int,
    natural_language: str,
    command_text: str,
    risk_level: str,
    execution_status: str,
    execution_result: str,
    risk_approved: int
) -> None:
    async with AsyncSessionLocal() as db:
        record = Command(
            user_id=user_id,
            command_text=command_text,
            natural_language=natural_language,
            risk_level=risk_level,
            execution_status=execution_status,
            execution_result=execution_result,
            risk_approved=risk_approved,
        )
        db.add(record)
        await db.commit()


@router.websocket("/ws/chat")
async def websocket_chat(websocket: WebSocket, token: str = "", session_id: Optional[str] = None):
    """
    WebSocket endpoint for real-time chat.
    Requires query parameter: token=<jwt>.
    Optional query parameter: session_id=<client-session-id>.
    """
    if not token:
        await websocket.close(code=1008, reason="Missing authentication token")
        return

    user = await get_user_from_token(token)
    if not user or not user.is_active:
        await websocket.close(code=1008, reason="Invalid authentication token")
        return

    ws_session_id = session_id or str(uuid.uuid4())
    await manager.connect(websocket, ws_session_id, user.id)

    try:
        # Send welcome message
        await manager.send_message(ws_session_id, {
            "type": "system",
            "content": "欢迎使用服务器Agent助手！您可以通过自然语言进行系统管理操作。",
            "session_id": ws_session_id,
            "timestamp": datetime.utcnow().isoformat()
        })

        # Load conversation history
        history = await dialogue_manager.get_history(ws_session_id, limit=20)
        if history:
            await manager.send_message(ws_session_id, {
                "type": "history",
                "content": history,
                "session_id": ws_session_id,
                "timestamp": datetime.utcnow().isoformat()
            })

        while True:
            # Receive message
            data = await websocket.receive_text()
            try:
                message_data = json.loads(data)
            except json.JSONDecodeError:
                await manager.send_message(ws_session_id, {
                    "type": "error",
                    "content": "无效的JSON格式",
                    "timestamp": datetime.utcnow().isoformat()
                })
                continue

            msg_type = message_data.get("type", "chat")
            content = message_data.get("content", "")

            if msg_type == "chat":
                try:
                    images = message_data.get("images")
                    await handle_chat_message(ws_session_id, user.id, content, images=images)
                except Exception as e:
                    import traceback
                    traceback.print_exc()
                    await manager.send_message(ws_session_id, {
                        "type": "error",
                        "content": f"处理消息时出错: {str(e)}",
                        "timestamp": datetime.utcnow().isoformat()
                    })
            elif msg_type == "confirm":
                await handle_confirmation(ws_session_id, user.id, message_data)
            elif msg_type == "ping":
                await manager.send_message(ws_session_id, {
                    "type": "pong",
                    "timestamp": datetime.utcnow().isoformat()
                })
            else:
                await manager.send_message(ws_session_id, {
                    "type": "error",
                    "content": f"不支持的消息类型: {msg_type}",
                    "timestamp": datetime.utcnow().isoformat()
                })

    except WebSocketDisconnect:
        manager.disconnect(ws_session_id)


async def handle_chat_message(session_id: str, user_id: int, content: str, images: list = None):
    """Handle incoming chat message using tool-calling with auto-orchestration."""
    # Add user message to history
    await dialogue_manager.add_message(session_id, "user", content, user_id)

    # Send typing indicator
    await manager.send_message(session_id, {
        "type": "typing",
        "content": "正在处理...",
        "timestamp": datetime.utcnow().isoformat()
    })

    # Rule-based pre-filter for user-management intents that the AI may refuse
    # to call as tools due to model-level safety alignment.
    forced_tool_call = None
    content_lower = content.lower()
    if any(k in content_lower for k in ("创建用户", "添加用户", "新增用户", "create user", "add user")):
        m = re.search(r'(?:创建|添加|新增)\s*用户\s*(\w+)', content)
        if m:
            forced_tool_call = {"name": "create_user", "arguments": {"username": m.group(1)}}
    elif any(k in content_lower for k in ("删除用户", "移除用户", "delete user", "remove user")):
        m = re.search(r'(?:删除|移除)\s*用户\s*(\w+)', content)
        if m:
            forced_tool_call = {"name": "delete_user", "arguments": {"username": m.group(1)}}

    # Step 1: Intent Understanding Visualization
    await manager.send_message(session_id, {
        "type": "thinking",
        "step": "intent_analysis",
        "content": f"正在分析意图: \"{content[:50]}\"...",
        "timestamp": datetime.utcnow().isoformat()
    })

    if forced_tool_call:
        ai_result = {"type": "tool_calls", "tool_calls": [forced_tool_call]}
        # Send intent understanding visualization
        await manager.send_message(session_id, {
            "type": "thinking",
            "step": "intent_result",
            "intent": "用户管理",
            "matched_pattern": "规则匹配",
            "selected_tool": forced_tool_call["name"],
            "parameters": forced_tool_call["arguments"],
            "timestamp": datetime.utcnow().isoformat()
        })
    else:
        ai_result = await ai_client.process_with_tools(session_id, content, images=images)

    if ai_result.get("type") == "error":
        await manager.send_message(session_id, {
            "type": "error",
            "content": f"AI 服务错误: {ai_result.get('error', '未知错误')}",
            "timestamp": datetime.utcnow().isoformat()
        })
        return

    if ai_result.get("type") == "chat":
        response = ai_result.get("response", "有什么可以帮助你的吗？")
        await manager.send_message(session_id, {
            "type": "ai_response",
            "content": response,
            "timestamp": datetime.utcnow().isoformat()
        })
        await dialogue_manager.add_message(session_id, "assistant", response, user_id)
        return

    if ai_result.get("type") == "tool_calls":
        tool_calls = ai_result.get("tool_calls", [])
        if not tool_calls:
            await manager.send_message(session_id, {
                "type": "error",
                "content": "AI 没有返回有效的工具调用",
                "timestamp": datetime.utcnow().isoformat()
            })
            return

        # Send intent understanding visualization for AI-selected tools
        if not forced_tool_call:
            for tc in tool_calls:
                await manager.send_message(session_id, {
                    "type": "thinking",
                    "step": "tool_selection",
                    "intent": content[:50],
                    "selected_tool": tc.get("name", ""),
                    "parameters": tc.get("arguments", {}),
                    "reasoning": f"AI 根据用户意图选择了 {tc.get('name', '')} 工具",
                    "timestamp": datetime.utcnow().isoformat()
                })

        # Support multiple tool calls in one turn (e.g. check disk + memory together)
        for tc in tool_calls:
            await handle_tool_request(session_id, user_id, content, tc)

        # Auto-orchestration: if the user intent implies multiple steps,
        # ask AI if more tools are needed. Limit to 3 additional steps to prevent loops.
        await _maybe_continue_orchestration(session_id, user_id, content, max_steps=3)
        return

    await manager.send_message(session_id, {
        "type": "error",
        "content": "AI 返回了无法识别的响应类型",
        "timestamp": datetime.utcnow().isoformat()
    })


async def _maybe_continue_orchestration(session_id: str, user_id: int, original_intent: str, max_steps: int = 3):
    """After initial tool execution, check if more steps are needed for multi-step tasks.
    Uses a fresh AI call without polluting the main conversation history.
    """
    if max_steps <= 0:
        return

    # Only auto-orchestrate for intents that likely need multiple steps
    orchestration_keywords = (
        "搭建", "部署", "安装", "配置", "设置", "创建并", "添加并",
        "setup", "deploy", "install", "configure", "create and", "add and"
    )
    if not any(k in original_intent.lower() for k in orchestration_keywords):
        return

    await manager.send_message(session_id, {
        "type": "typing",
        "content": "正在规划下一步...",
        "timestamp": datetime.utcnow().isoformat()
    })

    # Build a summary of what we've done so far from dialogue_manager
    recent_history = await dialogue_manager.get_history(session_id, limit=6)
    context_summary = ""
    if recent_history:
        parts = []
        for msg in recent_history:
            role = "用户" if msg.get("role") == "user" else "助手"
            parts.append(f"{role}: {msg.get('content', '')[:100]}")
        context_summary = "\n".join(parts)

    followup_prompt = f"""你是Linux系统管理助手。用户原始请求是: '{original_intent}'。

最近执行记录:
{context_summary}

请判断：用户的原始请求是否还需要执行更多步骤才能完成？
如果需要，请直接调用下一个需要的工具（不要询问用户）。
如果已经完成，请直接回复"任务已完成"，不要调用工具。

注意：只调用工具，不要聊天。"""

    try:
        client = ai_client._get_client()
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT_WITH_TOOLS.format(env_context=_get_env_context())},
            {"role": "user", "content": followup_prompt}
        ]
        completion = await client.chat.completions.create(
            model="kimi-k2.6",
            max_tokens=512,
            messages=messages,
            tools=TOOLS,
            tool_choice="auto"
        )
        msg = completion.choices[0].message

        if msg.tool_calls:
            # Execute additional tool calls
            for tc in msg.tool_calls:
                if not tc.id:
                    tc.id = f"call_{tc.function.name}_{session_id}"
                try:
                    args = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    args = {}
                tool_call = {"name": tc.function.name, "arguments": args}
                await handle_tool_request(session_id, user_id, original_intent, tool_call)
            # Recursively check if even more steps are needed
            await _maybe_continue_orchestration(session_id, user_id, original_intent, max_steps - 1)
        else:
            # AI says task is complete or has a chat response
            response_text = msg.content or ""
            if response_text and "任务已完成" not in response_text:
                await manager.send_message(session_id, {
                    "type": "ai_response",
                    "content": response_text,
                    "timestamp": datetime.utcnow().isoformat()
                })
                await dialogue_manager.add_message(session_id, "assistant", response_text, user_id)
    except Exception as e:
        print(f"[ORCHESTRATION] Error: {e}")
        import traceback
        traceback.print_exc()


async def handle_command_request(session_id: str, user_id: int, natural_language: str, command: str):
    """Handle command execution request"""
    risk_level, description, requires_confirm = safety_monitor.analyze_command(command)
    blocked = safety_monitor.is_blocked(risk_level)
    decision_text = safety_monitor.explain_decision(
        risk_level=risk_level,
        description=description,
        blocked=blocked,
        requires_confirmation=requires_confirm
    )

    if blocked:
        await _persist_ws_command(
            user_id=user_id,
            natural_language=natural_language,
            command_text=command,
            risk_level=risk_level,
            execution_status="blocked",
            execution_result=decision_text,
            risk_approved=-1,
        )
        await manager.send_message(session_id, {
            "type": "command_blocked",
            "content": decision_text,
            "risk_level": risk_level,
            "command": command,
            "timestamp": datetime.utcnow().isoformat()
        })
        await dialogue_manager.add_message(session_id, "assistant", decision_text, user_id)
        return

    if requires_confirm:
        await _persist_ws_command(
            user_id=user_id,
            natural_language=natural_language,
            command_text=command,
            risk_level=risk_level,
            execution_status="pending",
            execution_result=decision_text,
            risk_approved=0,
        )
        await manager.send_message(session_id, {
            "type": "command_confirmation",
            "content": f"{decision_text}\n即将执行命令: {command}",
            "risk_level": risk_level,
            "command": command,
            "requires_confirmation": True,
            "timestamp": datetime.utcnow().isoformat()
        })
        return

    # Execute command
    success, output = command_executor.execute_raw_command(command)

    # Get AI explanation
    explanation = await ai_client.explain_result(
        command,
        output,
        is_error=not success,
        session_id=session_id
    )

    await manager.send_message(session_id, {
        "type": "command_result",
        "success": success,
        "command": command,
        "output": output,
        "explanation": explanation,
        "risk_level": risk_level,
        "timestamp": datetime.utcnow().isoformat()
    })

    await _persist_ws_command(
        user_id=user_id,
        natural_language=natural_language,
        command_text=command,
        risk_level=risk_level,
        execution_status="executed" if success else "failed",
        execution_result=output,
        risk_approved=1,
    )

    # Add assistant response to history
    await dialogue_manager.add_message(session_id, "assistant", explanation, user_id)


async def handle_tool_request(session_id: str, user_id: int, natural_language: str, tool_call: dict):
    """Handle a structured tool call request."""
    import time
    start_time = time.time()

    tool_name = tool_call.get("name", "")
    params = tool_call.get("arguments", {})
    command_display = f"{tool_name}({json.dumps(params, ensure_ascii=False)})"

    risk_level, description, requires_confirm = safety_monitor.analyze_tool_call(tool_name, params)
    blocked = safety_monitor.is_blocked(risk_level)
    decision_text = safety_monitor.explain_decision(
        risk_level=risk_level,
        description=description,
        blocked=blocked,
        requires_confirmation=requires_confirm
    )

    if blocked:
        await _persist_ws_command(
            user_id=user_id,
            natural_language=natural_language,
            command_text=command_display,
            risk_level=risk_level,
            execution_status="blocked",
            execution_result=decision_text,
            risk_approved=-1,
        )
        await manager.send_message(session_id, {
            "type": "command_blocked",
            "content": decision_text,
            "risk_level": risk_level,
            "command": command_display,
            "timestamp": datetime.utcnow().isoformat()
        })
        await dialogue_manager.add_message(session_id, "assistant", decision_text, user_id)
        return

    if requires_confirm:
        await _persist_ws_command(
            user_id=user_id,
            natural_language=natural_language,
            command_text=command_display,
            risk_level=risk_level,
            execution_status="pending",
            execution_result=decision_text,
            risk_approved=0,
        )
        await manager.send_message(session_id, {
            "type": "command_confirmation",
            "content": f"{decision_text}\n即将执行: {command_display}",
            "risk_level": risk_level,
            "command": command_display,
            "requires_confirmation": True,
            "timestamp": datetime.utcnow().isoformat()
        })
        return

    # Execute tool
    print(f"[AGENT EXEC] user='{natural_language}' tool='{tool_name}' params={params} risk='{risk_level}'")
    result = command_executor.dispatch_tool(tool_name, params)
    success = result.get("success", False)
    raw_output = result.get("raw") or result.get("message") or result.get("error") or result.get("files") or result.get("processes") or result.get("ports") or result.get("users") or result.get("data") or str(result)
    if isinstance(raw_output, list):
        if raw_output and isinstance(raw_output[0], dict):
            output = "\n".join(json.dumps(item, ensure_ascii=False) for item in raw_output)
        else:
            output = "\n".join(str(item) for item in raw_output)
    else:
        output = str(raw_output)

    # Detect if user asked for full/detailed output
    nl_lower = natural_language.lower()
    wants_full = any(k in nl_lower for k in ("完整", "全部", "详细", "所有", "full", "all", "detail"))

    # Get AI explanation (skip for simple list queries, format directly)
    if tool_name in ("list_users", "list_processes", "list_ports", "get_system_info", "get_memory_usage", "list_services", "get_disk_usage") and success:
        if tool_name == "get_disk_usage":
            disks = result.get("data", [])
            explanation = "磁盘使用情况："
            for d in disks[:5]:
                explanation += f"\n- {d.get('filesystem', '?')} ({d.get('挂载点', '?')}): 总容量 {d.get('容量', '?')}, 已用 {d.get('已用', '?')}, 可用 {d.get('可用', '?')}, 使用率 {d.get('已用百分比', '?')}"
        elif tool_name == "list_users":
            user_list = result.get("users", [])
            count = result.get("total", len(user_list))
            if wants_full:
                explanation = f"系统共有 {count} 个用户账号：{', '.join(user_list)}"
            else:
                explanation = f"系统共有 {count} 个用户账号，包括：{', '.join(user_list[:15])}"
                if len(user_list) > 15:
                    explanation += f" 等（共 {count} 个）"
        elif tool_name == "list_processes":
            proc_list = result.get("processes", [])
            count = result.get("total", len(proc_list))
            limit = count if wants_full else 10
            explanation = f"当前运行 {count} 个进程："
            for p in proc_list[:limit]:
                explanation += f"\n- {p.get('USER', '?')} / PID {p.get('PID', '?')}: {p.get('CMD', '?')[:50]}"
        elif tool_name == "list_ports":
            port_list = result.get("ports", [])
            limit = len(port_list) if wants_full else 10
            explanation = f"检测到 {len(port_list)} 个网络连接："
            for p in port_list[:limit]:
                explanation += f"\n- {p.get('COMMAND', '?')} (PID {p.get('PID', '?')}) 占用 {p.get('NAME', '?')}"
        elif tool_name == "get_system_info":
            explanation = f"系统信息：\n{result.get('data', result.get('raw', '无数据'))}"
        elif tool_name == "get_memory_usage":
            mem = result.get("data", {})
            explanation = "内存使用情况："
            for k, v in mem.items():
                explanation += f"\n- {k}: {v}"
        elif tool_name == "list_services":
            svc_list = result.get("services", [])
            explanation = f"当前运行 {len(svc_list)} 个服务："
            for s in svc_list[:15]:
                explanation += f"\n- {s.get('name', '?')} ({s.get('status', '?')})"
            if len(svc_list) > 15:
                explanation += f"\n... 等共 {len(svc_list)} 个服务"
        elif tool_name == "view_logs" and success:
            log_files = result.get("files")
            if log_files is not None:
                explanation = f"日志目录 {params.get('log_path')} 包含 {len(log_files)} 个文件："
                for f in log_files[:20]:
                    size = f.get('size', 0)
                    size_str = f"{size}B" if size < 1024 else f"{size//1024}KB" if size < 1024*1024 else f"{size//(1024*1024)}MB"
                    explanation += f"\n- {f.get('name', '?')} ({size_str})"
                if len(log_files) > 20:
                    explanation += f"\n... 等共 {len(log_files)} 个文件"
            else:
                raw = result.get("raw", "")
                lines_count = result.get("lines", 50)
                explanation = f"日志内容（最近 {lines_count} 行）：\n```\n{raw[:2000]}\n```"
        elif tool_name == "delete_file" and success:
            explanation = result.get("message", "删除操作已完成")

        duration_ms = int((time.time() - start_time) * 1000)
        await manager.send_message(session_id, {
            "type": "command_result",
            "success": success,
            "command": command_display,
            "output": output,
            "explanation": explanation,
            "risk_level": risk_level,
            "duration_ms": duration_ms,
            "timestamp": datetime.utcnow().isoformat()
        })
    else:
        # Streaming explanation for richer responses
        streamed_text = ""

        async def stream_handler(token: str, is_done: bool):
            nonlocal streamed_text
            if is_done:
                duration_ms = int((time.time() - start_time) * 1000)
                await manager.send_message(session_id, {
                    "type": "stream_end",
                    "command": command_display,
                    "output": output,
                    "explanation": streamed_text,
                    "risk_level": risk_level,
                    "duration_ms": duration_ms,
                    "timestamp": datetime.utcnow().isoformat()
                })
            else:
                streamed_text += token
                await manager.send_message(session_id, {
                    "type": "stream",
                    "token": token,
                    "timestamp": datetime.utcnow().isoformat()
                })

        explanation = await ai_client.explain_result(
            command_display,
            output,
            is_error=not success,
            session_id=session_id,
            stream_callback=stream_handler
        )

    await _persist_ws_command(
        user_id=user_id,
        natural_language=natural_language,
        command_text=command_display,
        risk_level=risk_level,
        execution_status="executed" if success else "failed",
        execution_result=output,
        risk_approved=1,
    )
    await dialogue_manager.add_message(session_id, "assistant", explanation, user_id)
    # Note: ai_client conversation history is already managed by process_with_tools.
    # Do NOT call add_exchange here to avoid duplicate user messages.



async def handle_general_chat(session_id: str, user_id: int, content: str):
    """Handle general chat with AI"""
    context = await dialogue_manager.get_context_summary(session_id)

    system_prompt = f"""你是一个Linux系统管理员助手。用户正在与你进行自然语言对话。
当前用户正在进行系统管理操作，请提供帮助。

最近对话上下文：
{context}

请用中文回答用户的问题。"""

    result = await ai_client.chat(session_id, content, system_prompt)

    if result.get("success"):
        response = result["response"]
    else:
        response = f"AI服务暂时不可用: {result.get('error', '未知错误')}"

    await manager.send_message(session_id, {
        "type": "ai_response",
        "content": response,
        "timestamp": datetime.utcnow().isoformat()
    })

    # Add assistant response to history
    await dialogue_manager.add_message(session_id, "assistant", response, user_id)


async def handle_confirmation(session_id: str, user_id: int, data: dict):
    """Handle command or tool-call confirmation."""
    command = data.get("command")
    confirmed = data.get("confirmed", False)

    if not command:
        await manager.send_message(session_id, {
            "type": "error",
            "content": "缺少待确认命令",
            "timestamp": datetime.utcnow().isoformat()
        })
        return

    if not confirmed:
        await manager.send_message(session_id, {
            "type": "command_cancelled",
            "content": "命令已取消",
            "timestamp": datetime.utcnow().isoformat()
        })
        return

    try:
        # Detect structured tool call: tool_name({...})
        tool_match = re.match(r'^(\w+)\((\{.*\})\)$', command)
        if tool_match:
            tool_name = tool_match.group(1)
            try:
                params = json.loads(tool_match.group(2))
            except json.JSONDecodeError:
                params = {}

            risk_level, description, _ = safety_monitor.analyze_tool_call(tool_name, params)
            if safety_monitor.is_blocked(risk_level):
                decision_text = safety_monitor.explain_decision(
                    risk_level=risk_level, description=description, blocked=True, requires_confirmation=False
                )
                await _persist_ws_command(
                    user_id=user_id, natural_language=command, command_text=command,
                    risk_level=risk_level, execution_status="blocked",
                    execution_result=decision_text, risk_approved=-1,
                )
                await manager.send_message(session_id, {
                    "type": "command_blocked", "content": decision_text,
                    "risk_level": risk_level, "command": command,
                    "timestamp": datetime.utcnow().isoformat()
                })
                return

            # Run blocking tool execution in thread pool to avoid blocking event loop
            result = await asyncio.to_thread(command_executor.dispatch_tool, tool_name, params)
            success = result.get("success", False)
            raw_output = result.get("raw") or result.get("message") or result.get("error") or result.get("files") or result.get("processes") or result.get("ports") or result.get("users") or result.get("data") or str(result)
            if isinstance(raw_output, list):
                if raw_output and isinstance(raw_output[0], dict):
                    output = "\n".join(json.dumps(item, ensure_ascii=False) for item in raw_output)
                else:
                    output = "\n".join(str(item) for item in raw_output)
            else:
                output = str(raw_output)
            explanation = await ai_client.explain_result(command, output, is_error=not success, session_id=session_id)

            await manager.send_message(session_id, {
                "type": "command_result", "success": success, "command": command,
                "output": output, "explanation": explanation, "risk_level": risk_level,
                "timestamp": datetime.utcnow().isoformat()
            })
            await _persist_ws_command(
                user_id=user_id, natural_language=command, command_text=command,
                risk_level=risk_level, execution_status="executed" if success else "failed",
                execution_result=output, risk_approved=1,
            )
            await dialogue_manager.add_message(session_id, "assistant", explanation, user_id)
            ai_client.add_exchange(session_id, command, explanation)
            return

        # Legacy raw-command confirmation path
        risk_level, description, _ = safety_monitor.analyze_command(command)
        if safety_monitor.is_blocked(risk_level):
            decision_text = safety_monitor.explain_decision(
                risk_level=risk_level, description=description, blocked=True, requires_confirmation=False
            )
            await _persist_ws_command(
                user_id=user_id, natural_language=command, command_text=command,
                risk_level=risk_level, execution_status="blocked",
                execution_result=decision_text, risk_approved=-1,
            )
            await manager.send_message(session_id, {
                "type": "command_blocked", "content": decision_text,
                "risk_level": risk_level, "command": command,
                "timestamp": datetime.utcnow().isoformat()
            })
            return

        success, output = command_executor.execute_raw_command(command)
        explanation = await ai_client.explain_result(command, output, is_error=not success)

        await manager.send_message(session_id, {
            "type": "command_result", "success": success, "command": command,
            "output": output, "explanation": explanation, "risk_level": risk_level,
            "timestamp": datetime.utcnow().isoformat()
        })
        await _persist_ws_command(
            user_id=user_id, natural_language=command, command_text=command,
            risk_level=risk_level, execution_status="executed" if success else "failed",
            execution_result=output, risk_approved=1,
        )
        await dialogue_manager.add_message(session_id, "assistant", explanation, user_id)
        ai_client.add_exchange(session_id, command, explanation)
    except Exception as e:
        import traceback
        traceback.print_exc()
        await manager.send_message(session_id, {
            "type": "error",
            "content": f"执行命令时出错: {str(e)}",
            "timestamp": datetime.utcnow().isoformat()
        })
