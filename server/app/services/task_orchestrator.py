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
    """Orchestrate multi-step tasks with progress tracking and adaptive learning"""

    def __init__(self):
        self.active_tasks: Dict[int, Dict[str, Any]] = {}
        # Execution result cache: task_signature -> cached_result
        self._result_cache: Dict[str, Dict[str, Any]] = {}
        # Execution pattern history: command -> success_rate
        self._pattern_history: Dict[str, Dict[str, Any]] = {}
        # Max cache entries
        self._max_cache_size = 100

    def _get_task_signature(self, task_description: str, steps: List[Dict[str, str]]) -> str:
        """Generate a signature for caching task results."""
        import hashlib
        content = json.dumps({"desc": task_description, "steps": steps}, sort_keys=True, ensure_ascii=False)
        return hashlib.md5(content.encode()).hexdigest()[:16]

    def _record_pattern(self, command: str, success: bool, duration_ms: float = 0):
        """Record execution pattern for adaptive behavior."""
        if command not in self._pattern_history:
            self._pattern_history[command] = {"total": 0, "success": 0, "avg_duration_ms": 0}
        entry = self._pattern_history[command]
        entry["total"] += 1
        if success:
            entry["success"] += 1
        # Update rolling average duration
        old_avg = entry["avg_duration_ms"]
        entry["avg_duration_ms"] = (old_avg * (entry["total"] - 1) + duration_ms) / entry["total"]

    def _get_pattern_success_rate(self, command: str) -> float:
        """Get historical success rate for a command pattern."""
        entry = self._pattern_history.get(command)
        if not entry or entry["total"] == 0:
            return 1.0
        return entry["success"] / entry["total"]

    def _get_cached_result(self, task_description: str, steps: List[Dict[str, str]]) -> Optional[Dict[str, Any]]:
        """Check if a similar task has been executed recently."""
        sig = self._get_task_signature(task_description, steps)
        cached = self._result_cache.get(sig)
        if cached:
            # Check if cache is still fresh (within 5 minutes for volatile data)
            import time
            age = time.time() - cached.get("timestamp", 0)
            if age < 300:  # 5 minutes
                return cached["result"]
        return None

    def _cache_result(self, task_description: str, steps: List[Dict[str, str]], result: Dict[str, Any]):
        """Cache task execution result."""
        import time
        sig = self._get_task_signature(task_description, steps)
        # Evict oldest if cache is full
        if len(self._result_cache) >= self._max_cache_size:
            oldest = min(self._result_cache.keys(), key=lambda k: self._result_cache[k].get("timestamp", 0))
            del self._result_cache[oldest]
        self._result_cache[sig] = {"timestamp": time.time(), "result": result}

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
        """Execute a single task step with pattern learning"""
        import time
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
            self._record_pattern(command, success=False)
            return {
                "success": False,
                "error": f"命令被安全系统阻止: {risk_desc}",
                "risk_level": risk_level
            }

        # Adaptive: if historical success rate is low, add warning
        success_rate = self._get_pattern_success_rate(command)
        adaptive_warning = None
        if success_rate < 0.5 and self._pattern_history.get(command, {}).get("total", 0) >= 2:
            adaptive_warning = f"注意: 该命令历史成功率仅 {success_rate*100:.0f}%"

        # Execute command
        start = time.time()
        success, output = command_executor.execute_raw_command(command)
        duration_ms = (time.time() - start) * 1000

        # Record pattern for learning
        self._record_pattern(command, success, duration_ms)

        result = {
            "success": success,
            "step": description,
            "command": command,
            "output": output,
            "risk_level": risk_level,
            "requires_confirmation": requires_confirm,
            "duration_ms": round(duration_ms, 2)
        }
        if adaptive_warning:
            result["adaptive_warning"] = adaptive_warning
        return result

    async def execute_task(
        self,
        task_id: int,
        user_id: int,
        confirmed: bool = False,
        step_confirmations: Dict[int, bool] = None
    ) -> Dict[str, Any]:
        """Execute all steps in a task with caching and pattern learning"""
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

            # Check cache for fully completed similar tasks
            if current_step == 0:
                cached = self._get_cached_result(task.task_description, steps)
                if cached:
                    task.status = "completed"
                    task.current_step = len(steps)
                    task.result = json.dumps(cached.get("results", []), ensure_ascii=False)
                    await db.commit()
                    return {
                        "success": True,
                        "message": "任务完成 (来自缓存结果)",
                        "results": cached.get("results", []),
                        "cached": True
                    }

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

            # All steps completed - cache the result
            task.status = "completed"
            task.result = json.dumps(results, ensure_ascii=False)
            await db.commit()
            self._cache_result(task.task_description, steps, {"results": results})

            return {
                "success": True,
                "message": f"任务完成，共 {len(steps)} 个步骤",
                "results": results,
                "cached": False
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

        # Compound task: create user + set password + add to sudo
        if ("创建" in task_lower or "添加" in task_lower or "新增" in task_lower) and "用户" in task_lower:
            match = re.search(r'(?:创建|添加|新增)\s*用户\s*(\w+)', task_lower)
            username = match.group(1) if match else "newuser"
            steps.append({
                "description": f"创建用户 {username}",
                "command": f"useradd {username}"
            })
            # Check if password setup is requested
            if "密码" in task_lower or "passwd" in task_lower:
                # Extract password if specified
                pwd_match = re.search(r'密码[:：]?\s*(\S+)', task_lower)
                password = pwd_match.group(1) if pwd_match else "changeme"
                steps.append({
                    "description": f"设置用户 {username} 的密码",
                    "command": f"echo '{username}:{password}' | chpasswd"
                })
            # Check if sudo group is requested
            if "sudo" in task_lower or "管理员" in task_lower or "权限" in task_lower:
                steps.append({
                    "description": f"将用户 {username} 添加到 sudo 组",
                    "command": f"usermod -aG sudo {username}"
                })
        elif "删除" in task_lower and "用户" in task_lower:
            match = re.search(r'(?:删除)\s*用户\s*(\w+)', task_lower)
            username = match.group(1) if match else "olduser"
            steps.append({
                "description": f"删除用户 {username}",
                "command": f"userdel {username}"
            })
        elif "用户" in task_lower or "user" in task_lower:
            steps.append({
                "description": "查看用户列表",
                "command": "cut -d: -f1 /etc/passwd"
            })

        if "磁盘" in task_lower or "硬盘" in task_lower or "存储" in task_lower:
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

        if "内存" in task_lower or "memory" in task_lower:
            steps.append({
                "description": "查看内存使用情况",
                "command": "free -h"
            })

        if "文件" in task_lower or "file" in task_lower:
            if "搜索" in task_lower or "search" in task_lower or "找" in task_lower:
                match = re.search(r'(?:搜索|查找|找)\s*(\S+)', task_lower)
                pattern = match.group(1) if match else "*"
                steps.append({
                    "description": f"搜索文件 {pattern}",
                    "command": f"find /home -maxdepth 5 -name '{pattern}' -type f"
                })

        # Web server setup compound task
        if any(k in task_lower for k in ("搭建", "部署", "安装", "web服务器", "nginx", "apache")):
            if "nginx" in task_lower or "web" in task_lower:
                steps.append({
                    "description": "更新包列表",
                    "command": "apt-get update"
                })
                steps.append({
                    "description": "安装 nginx",
                    "command": "apt-get install -y nginx"
                })
                steps.append({
                    "description": "启动 nginx 服务",
                    "command": "service nginx start"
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
