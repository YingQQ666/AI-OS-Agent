from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
import json
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.user import User
from app.models.command import Command
from app.models.database import get_db
from app.routers.auth import get_current_user
from app.services.executor import command_executor
from app.services.safety_monitor import safety_monitor
from app.services.ai_client import ai_client
from app.services.task_orchestrator import task_orchestrator

router = APIRouter(prefix="/api", tags=["System API"])


class ExecuteRequest(BaseModel):
    command: str
    confirmed: bool = False


class CommandResponse(BaseModel):
    success: bool
    message: str
    data: Optional[Any] = None
    risk_level: Optional[str] = None
    requires_confirmation: bool = False


class TaskRequest(BaseModel):
    task: str


class TaskExecuteRequest(BaseModel):
    confirmed: bool = False
    step_confirmations: Dict[int, bool] = Field(default_factory=dict)


async def _persist_command(
    db: AsyncSession,
    user_id: int,
    natural_language: str,
    command_text: str,
    risk_level: str,
    execution_status: str,
    execution_result: Optional[str],
    risk_approved: int
) -> None:
    command_record = Command(
        user_id=user_id,
        command_text=command_text,
        natural_language=natural_language,
        risk_level=risk_level,
        risk_approved=risk_approved,
        execution_status=execution_status,
        execution_result=execution_result
    )
    db.add(command_record)
    await db.commit()


async def _log_risk_if_needed(
    db: AsyncSession,
    user_id: int,
    risk_level: str,
    description: str,
    command: str,
    action_taken: str
) -> None:
    if safety_monitor.get_risk_level_number(risk_level) >= 2:
        await safety_monitor.log_risk_event(
            db=db,
            event_type="command_risk_assessment",
            risk_level=risk_level,
            description=description,
            command_pattern=command,
            user_id=user_id,
            action_taken=action_taken
        )


@router.get("/disk")
async def get_disk_info(current_user: User = Depends(get_current_user)) -> Dict[str, Any]:
    """Get disk usage information"""
    result = command_executor.execute_disk_check()
    return {
        "success": result["success"],
        "data": result.get("data", []),
        "raw": result.get("raw", ""),
        "message": "磁盘使用情况查询成功" if result["success"] else f"查询失败: {result.get('error')}"
    }


@router.post("/files")
async def search_files(
    path: str = "/home",
    name_pattern: str = "*",
    max_depth: int = 5,
    current_user: User = Depends(get_current_user)
) -> Dict[str, Any]:
    """Search for files"""
    result = command_executor.execute_file_search(path, name_pattern, max_depth)
    return {
        "success": result["success"],
        "files": result.get("files", []),
        "total": result.get("total", 0),
        "message": f"找到 {result.get('total', 0)} 个文件" if result["success"] else f"搜索失败: {result.get('error')}"
    }


@router.get("/processes")
async def get_processes(
    extended: bool = False,
    current_user: User = Depends(get_current_user)
) -> Dict[str, Any]:
    """Get process list"""
    result = command_executor.execute_process_list(extended)
    return {
        "success": result["success"],
        "processes": result.get("processes", []),
        "total": result.get("total", 0),
        "message": f"获取到 {result.get('total', 0)} 个进程" if result["success"] else f"查询失败: {result.get('error')}"
    }


@router.get("/ports")
async def get_ports(
    port: Optional[int] = None,
    current_user: User = Depends(get_current_user)
) -> Dict[str, Any]:
    """Get port information"""
    result = command_executor.execute_port_check(port)
    return {
        "success": result["success"],
        "ports": result.get("ports", []),
        "message": f"获取到 {len(result.get('ports', []))} 个端口" if result["success"] else f"查询失败: {result.get('error')}"
    }


@router.get("/users")
async def get_users(current_user: User = Depends(get_current_user)) -> Dict[str, Any]:
    """Get user list"""
    result = command_executor.execute_user_list()
    return {
        "success": result["success"],
        "users": result.get("users", []),
        "total": result.get("total", 0),
        "message": f"获取到 {result.get('total', 0)} 个用户" if result["success"] else f"查询失败: {result.get('error')}"
    }


@router.post("/users")
async def create_user(
    username: str,
    password: Optional[str] = None,
    confirmed: bool = False,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Dict[str, Any]:
    """Create a new user"""
    risk_level, description, requires_confirm = safety_monitor.analyze_tool_call("create_user", {"username": username})
    blocked = safety_monitor.is_blocked(risk_level)
    decision_text = safety_monitor.explain_decision(
        risk_level=risk_level,
        description=description,
        blocked=blocked,
        requires_confirmation=requires_confirm
    )

    if blocked:
        await _log_risk_if_needed(db, current_user.id, risk_level, description, f"useradd {username}", "blocked")
        return {
            "success": False,
            "message": decision_text,
            "risk_level": risk_level,
            "requires_confirmation": False
        }

    if requires_confirm and not confirmed:
        await _log_risk_if_needed(db, current_user.id, risk_level, description, f"useradd {username}", "confirmation_required")
        return {
            "success": False,
            "message": decision_text,
            "risk_level": risk_level,
            "requires_confirmation": True
        }

    result = command_executor.execute_user_add(username, password)
    await _log_risk_if_needed(
        db,
        current_user.id,
        risk_level,
        description,
        f"useradd {username}",
        "executed" if result.get("success") else "failed"
    )

    return {
        "success": result["success"],
        "message": result.get("message", result.get("error", "未知错误")),
        "risk_level": risk_level,
        "requires_confirmation": False
    }


@router.delete("/users/{username}")
async def delete_user(
    username: str,
    confirmed: bool = False,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Dict[str, Any]:
    """Delete a user"""
    risk_level, description, requires_confirm = safety_monitor.analyze_tool_call("delete_user", {"username": username})
    blocked = safety_monitor.is_blocked(risk_level)
    decision_text = safety_monitor.explain_decision(
        risk_level=risk_level,
        description=description,
        blocked=blocked,
        requires_confirmation=requires_confirm
    )

    if blocked:
        await _log_risk_if_needed(db, current_user.id, risk_level, description, f"userdel {username}", "blocked")
        return {
            "success": False,
            "message": decision_text,
            "risk_level": risk_level,
            "requires_confirmation": False
        }

    if requires_confirm and not confirmed:
        await _log_risk_if_needed(db, current_user.id, risk_level, description, f"userdel {username}", "confirmation_required")
        return {
            "success": False,
            "message": decision_text,
            "risk_level": risk_level,
            "requires_confirmation": True
        }

    result = command_executor.execute_user_del(username)
    await _log_risk_if_needed(
        db,
        current_user.id,
        risk_level,
        description,
        f"userdel {username}",
        "executed" if result.get("success") else "failed"
    )

    return {
        "success": result["success"],
        "message": result.get("message", result.get("error", "未知错误")),
        "risk_level": risk_level,
        "requires_confirmation": False
    }


@router.post("/execute", response_model=CommandResponse)
async def execute_command(
    request: ExecuteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> CommandResponse:
    """Execute a system command with AI-powered natural language understanding"""
    nl_command = request.command.strip()

    # Check if input is a greeting
    greeting_patterns = ['你好', 'hello', 'hi', '嗨', '嘿', '您好', '早上好', '晚上好', '晚安']
    is_greeting = any(p in nl_command.lower() for p in greeting_patterns) and len(nl_command) < 10

    # Rule-based pre-filter for user-management intents that the AI may refuse
    # to call as tools due to model-level safety alignment.
    forced_tool_call = None
    import re
    nl_lower = nl_command.lower()
    if any(k in nl_lower for k in ("创建用户", "添加用户", "新增用户", "create user", "add user")):
        m = re.search(r'(?:创建|添加|新增)\s*用户\s*(\w+)', nl_command)
        if m:
            forced_tool_call = {"name": "create_user", "arguments": {"username": m.group(1)}}
    elif any(k in nl_lower for k in ("删除用户", "移除用户", "delete user", "remove user")):
        m = re.search(r'(?:删除|移除)\s*用户\s*(\w+)', nl_command)
        if m:
            forced_tool_call = {"name": "delete_user", "arguments": {"username": m.group(1)}}

    # Use a stable session per user so multi-turn HTTP requests share context
    http_session = f"http_{current_user.id}_session"

    if forced_tool_call:
        ai_result = {"type": "tool_calls", "tool_calls": [forced_tool_call]}
    else:
        # AI-first: use tool-calling to interpret the natural language instruction
        ai_result = await ai_client.process_with_tools(
            session_id=http_session,
            user_message=nl_command
        )

    if ai_result.get("type") == "error":
        return CommandResponse(
            success=False,
            message=f"AI 服务错误: {ai_result.get('error', '未知错误')}",
            risk_level="low",
            requires_confirmation=False
        )

    if ai_result.get("type") == "chat":
        # General conversation or greeting
        return CommandResponse(
            success=True,
            message=ai_result.get("response", "有什么可以帮助你的吗？"),
            risk_level="low",
            requires_confirmation=False
        )

    if ai_result.get("type") == "tool_calls":
        tool_calls = ai_result.get("tool_calls", [])
        if not tool_calls:
            return CommandResponse(
                success=False,
                message="AI 没有返回有效的工具调用",
                risk_level="low",
                requires_confirmation=False
            )

        # Process the first tool call (single-step for now)
        tc = tool_calls[0]
        tool_name = tc.get("name", "")
        params = tc.get("arguments", {})
        command_display = f"{tool_name}({json.dumps(params, ensure_ascii=False)})"

        # Risk analysis for structured tool call
        risk_level, description, requires_confirm = safety_monitor.analyze_tool_call(tool_name, params)
        blocked = safety_monitor.is_blocked(risk_level)
        decision_text = safety_monitor.explain_decision(
            risk_level=risk_level,
            description=description,
            blocked=blocked,
            requires_confirmation=requires_confirm
        )

        if blocked:
            await _log_risk_if_needed(db, current_user.id, risk_level, description, command_display, "blocked")
            await _persist_command(
                db=db,
                user_id=current_user.id,
                natural_language=nl_command,
                command_text=command_display,
                risk_level=risk_level,
                execution_status="blocked",
                execution_result=decision_text,
                risk_approved=-1
            )
            return CommandResponse(
                success=False,
                message=decision_text,
                risk_level=risk_level,
                requires_confirmation=False
            )

        if requires_confirm and not request.confirmed:
            await _log_risk_if_needed(db, current_user.id, risk_level, description, command_display, "confirmation_required")
            await _persist_command(
                db=db,
                user_id=current_user.id,
                natural_language=nl_command,
                command_text=command_display,
                risk_level=risk_level,
                execution_status="pending",
                execution_result=decision_text,
                risk_approved=0
            )
            return CommandResponse(
                success=False,
                message=decision_text,
                risk_level=risk_level,
                requires_confirmation=True
            )

        # Execute tool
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

        # Get AI explanation (skip for simple list queries, format directly)
        if tool_name in ("list_users", "list_processes", "list_ports") and success:
            if tool_name == "list_users":
                user_list = result.get("users", [])
                count = result.get("total", len(user_list))
                explanation = f"系统共有 {count} 个用户账号，包括：{', '.join(user_list[:15])}"
                if len(user_list) > 15:
                    explanation += f" 等（共 {count} 个）"
            elif tool_name == "list_processes":
                proc_list = result.get("processes", [])
                count = result.get("total", len(proc_list))
                explanation = f"当前运行 {count} 个进程，主要包括："
                for p in proc_list[:10]:
                    explanation += f"\n- {p.get('USER', '?')} / PID {p.get('PID', '?')}: {p.get('CMD', '?')[:50]}"
            elif tool_name == "list_ports":
                port_list = result.get("ports", [])
                explanation = f"检测到 {len(port_list)} 个网络连接："
                for p in port_list[:10]:
                    explanation += f"\n- {p.get('COMMAND', '?')} (PID {p.get('PID', '?')}) 占用 {p.get('NAME', '?')}"
        elif tool_name == "get_disk_usage" and success:
            disk_data = result.get("data", {})
            if isinstance(disk_data, list) and disk_data:
                disk_data = disk_data[0]
            if isinstance(disk_data, dict):
                total = disk_data.get("容量", disk_data.get("total", "未知"))
                used = disk_data.get("已用", disk_data.get("used", "未知"))
                free = disk_data.get("可用", disk_data.get("free", "未知"))
                percent = disk_data.get("已用百分比", disk_data.get("percent", "未知"))
                mount = disk_data.get("挂载点", disk_data.get("mount", "/"))
                explanation = f"磁盘使用情况（{mount}）：总容量 {total}，已用 {used}（{percent}），剩余 {free}。"
            else:
                explanation = f"磁盘使用情况：{str(disk_data)[:200]}"
        elif tool_name == "get_system_info" and success:
            explanation = f"系统信息：\n{result.get('data', result.get('raw', '无数据'))}"
        else:
            explanation = await ai_client.explain_result(
                command_display,
                output,
                is_error=not success,
                session_id=http_session
            )
            if not explanation:
                explanation = f"命令执行{'失败' if not success else '成功'}，结果如下：\n{output}" if output else "命令已执行，但未返回详细结果。"

        await _log_risk_if_needed(
            db,
            current_user.id,
            risk_level,
            description,
            command_display,
            "executed" if success else "failed"
        )
        await _persist_command(
            db=db,
            user_id=current_user.id,
            natural_language=nl_command,
            command_text=command_display,
            risk_level=risk_level,
            execution_status="executed" if success else "failed",
            execution_result=output,
            risk_approved=1 if request.confirmed or not requires_confirm else 0
        )

        return CommandResponse(
            success=success,
            message=explanation,
            data=output,
            risk_level=risk_level,
            requires_confirmation=False
        )

    # Fallback for unexpected response type
    return CommandResponse(
        success=False,
        message="AI 返回了无法识别的响应类型",
        risk_level="low",
        requires_confirmation=False
    )


@router.post("/tasks/decompose")
async def decompose_task(
    request: TaskRequest,
    current_user: User = Depends(get_current_user)
) -> Dict[str, Any]:
    """Decompose a natural language task into executable steps."""
    result = await task_orchestrator.decompose_task(request.task)
    return result


@router.post("/tasks")
async def create_task(
    request: TaskRequest,
    current_user: User = Depends(get_current_user)
) -> Dict[str, Any]:
    """Create a multi-step task from natural language description."""
    decomposition = await task_orchestrator.decompose_task(request.task)
    if not decomposition.get("success"):
        raise HTTPException(status_code=400, detail=decomposition.get("error", "任务拆解失败"))

    task = await task_orchestrator.create_task(
        user_id=current_user.id,
        task_description=request.task,
        steps=decomposition.get("steps", [])
    )

    return {
        "success": True,
        "task_id": task.id,
        "task_description": task.task_description,
        "steps": decomposition.get("steps", []),
        "status": task.status
    }


@router.post("/tasks/{task_id}/execute")
async def execute_task(
    task_id: int,
    request: TaskExecuteRequest,
    current_user: User = Depends(get_current_user)
) -> Dict[str, Any]:
    """Execute a previously created task."""
    return await task_orchestrator.execute_task(
        task_id=task_id,
        user_id=current_user.id,
        confirmed=request.confirmed,
        step_confirmations=request.step_confirmations
    )


@router.get("/tasks/{task_id}")
async def get_task(
    task_id: int,
    current_user: User = Depends(get_current_user)
) -> Dict[str, Any]:
    """Get task details."""
    task = await task_orchestrator.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Unauthorized")

    return {
        "success": True,
        "task": {
            "id": task.id,
            "description": task.task_description,
            "steps": json.loads(task.steps),
            "current_step": task.current_step,
            "status": task.status,
            "result": json.loads(task.result) if task.result else None,
            "created_at": task.created_at.isoformat() if task.created_at else None,
            "updated_at": task.updated_at.isoformat() if task.updated_at else None
        }
    }


@router.get("/tasks/{task_id}/progress")
async def get_task_progress(
    task_id: int,
    current_user: User = Depends(get_current_user)
) -> Dict[str, Any]:
    """Get task execution progress."""
    task = await task_orchestrator.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Unauthorized")

    progress = await task_orchestrator.get_task_progress(task_id)
    return {"success": True, "progress": progress}
