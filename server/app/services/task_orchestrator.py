import json
import re
from typing import Dict, List, Optional, Any
from app.models.database import AsyncSessionLocal
from app.models.task import Task
from app.services.executor import command_executor
from app.services.safety_monitor import safety_monitor


class TaskStep:
    """Represents a single step in a task"""

    def __init__(self, step_id: int, description: str, command: str = None):
        self.step_id = step_id
        self.description = description
        self.command = command
        self.status = "pending"  # pending, in_progress, completed, failed, skipped
        self.result = None
        self.error = None


class TaskOrchestrator:
    """Orchestrate multi-step tasks with progress tracking"""

    def __init__(self):
        self.active_tasks: Dict[int, Dict[str, Any]] = {}

    async def create_task(
        self,
        user_id: int,
        task_description: str,
        steps: List[Dict[str, str]]
    ) -> Task:
        """Create a new multi-step task"""
        async with AsyncSessionLocal() as db:
            task = Task(
                user_id=user_id,
                task_description=task_description,
                steps=json.dumps(steps),
                current_step=0,
                status="pending"
            )
            db.add(task)
            await db.commit()
            await db.refresh(task)
            return task

    async def get_task(self, task_id: int) -> Optional[Task]:
        """Get task by ID"""
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select
            result = await db.execute(select(Task).where(Task.id == task_id))
            return result.scalar_one_or_none()

    async def execute_step(
        self,
        task_id: int,
        step: Dict[str, str],
        dry_run: bool = False
    ) -> Dict[str, Any]:
        """Execute a single task step"""
        command = step.get("command")
        description = step.get("description", "")

        if dry_run:
            return {
                "success": True,
                "step": description,
                "command": command,
                "preview": True,
                "message": f"[预览] 将执行: {command}"
            }

        if not command:
            return {
                "success": True,
                "step": description,
                "message": f"步骤完成 (无命令): {description}"
            }

        # Check safety first
        risk_level, risk_desc, requires_confirm = safety_monitor.analyze_command(command)

        if safety_monitor.is_blocked(risk_level):
            return {
                "success": False,
                "error": f"命令被安全系统阻止: {risk_desc}",
                "risk_level": risk_level
            }

        # Execute command
        success, output = command_executor.execute_raw_command(command)

        return {
            "success": success,
            "step": description,
            "command": command,
            "output": output,
            "risk_level": risk_level,
            "requires_confirmation": requires_confirm
        }

    async def execute_task(
        self,
        task_id: int,
        user_id: int,
        confirmed: bool = False,
        step_confirmations: Dict[int, bool] = None
    ) -> Dict[str, Any]:
        """Execute all steps in a task"""
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            query = await db.execute(select(Task).where(Task.id == task_id))
            task = query.scalar_one_or_none()

            if not task:
                return {"success": False, "error": "Task not found"}

            if task.user_id != user_id:
                return {"success": False, "error": "Unauthorized"}

            steps = json.loads(task.steps)
            step_confirmations = step_confirmations or {}
            results = []
            current_step = task.current_step

            for i in range(current_step, len(steps)):
                step = steps[i]

                # Check if step needs confirmation
                command = step.get("command")
                if command:
                    risk_level, _, requires_confirm = safety_monitor.analyze_command(command)

                    if requires_confirm and not step_confirmations.get(i) and not confirmed:
                        return {
                            "success": False,
                            "error": "Confirmation required",
                            "step": i,
                            "message": f"步骤 {i+1} 需要确认: {step.get('description')}",
                            "risk_level": risk_level,
                            "requires_step_confirmation": True
                        }

                # Execute step
                result = await self.execute_step(task_id, step)
                results.append(result)

                # Update task progress
                if result["success"]:
                    task.current_step = i + 1
                    task.status = "in_progress"
                    task.result = json.dumps(results, ensure_ascii=False)
                    await db.commit()
                else:
                    task.status = "failed"
                    task.result = json.dumps(results, ensure_ascii=False)
                    await db.commit()
                    return {
                        "success": False,
                        "error": f"步骤 {i+1} 执行失败",
                        "results": results,
                        "failed_step": i
                    }

            # All steps completed
            task.status = "completed"
            task.result = json.dumps(results, ensure_ascii=False)
            await db.commit()

            return {
                "success": True,
                "message": f"任务完成，共 {len(steps)} 个步骤",
                "results": results
            }

    async def decompose_task(
        self,
        natural_language_task: str,
        context: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Use AI to decompose a natural language task into steps.
        This is a simplified version - in production, would call AI service.
        """
        # Simple rule-based decomposition for common tasks
        task_lower = natural_language_task.lower()

        steps = []

        if "磁盘" in task_lower or "硬盘" in task_lower:
            steps.append({
                "description": "查看磁盘使用情况",
                "command": "df -h"
            })

        if "进程" in task_lower or "process" in task_lower:
            steps.append({
                "description": "查看进程列表",
                "command": "ps -ef"
            })

        if "端口" in task_lower or "port" in task_lower:
            steps.append({
                "description": "查看端口占用",
                "command": "lsof -i"
            })

        if "用户" in task_lower or "user" in task_lower:
            if "创建" in task_lower or "add" in task_lower:
                # Extract username from task
                match = re.search(r'(?:创建|添加)\s*(\w+)\s*用户', task_lower)
                username = match.group(1) if match else "newuser"
                steps.append({
                    "description": f"创建用户 {username}",
                    "command": f"useradd {username}"
                })
            elif "删除" in task_lower or "del" in task_lower:
                match = re.search(r'(?:删除)\s*(\w+)\s*用户', task_lower)
                username = match.group(1) if match else "olduser"
                steps.append({
                    "description": f"删除用户 {username}",
                    "command": f"userdel {username}"
                })
            else:
                steps.append({
                    "description": "查看用户列表",
                    "command": "cut -d: -f1 /etc/passwd"
                })

        if "文件" in task_lower or "file" in task_lower:
            if "搜索" in task_lower or "search" in task_lower or "找" in task_lower:
                match = re.search(r'(?:搜索|查找|找)\s*(\S+)', task_lower)
                pattern = match.group(1) if match else "*"
                steps.append({
                    "description": f"搜索文件 {pattern}",
                    "command": f"find /home -maxdepth 5 -name '{pattern}' -type f"
                })

        if not steps:
            steps.append({
                "description": "执行任务",
                "command": None  # Would need AI to determine
            })

        return {
            "success": True,
            "task_description": natural_language_task,
            "steps": steps,
            "estimated_steps": len(steps)
        }

    async def get_task_progress(self, task_id: int) -> Dict[str, Any]:
        """Get current progress of a task"""
        task = await self.get_task(task_id)
        if not task:
            return {"error": "Task not found"}

        steps = json.loads(task.steps)
        return {
            "task_id": task.id,
            "description": task.task_description,
            "total_steps": len(steps),
            "current_step": task.current_step,
            "status": task.status,
            "progress_percent": int((task.current_step / len(steps)) * 100) if steps else 0
        }


task_orchestrator = TaskOrchestrator()
