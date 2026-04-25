import os
import re
import subprocess
from typing import Tuple, Optional
from app.models.risk_event import RiskEvent


class SafetyMonitor:
    """Security risk detection and prevention service with environment awareness"""

    # High risk patterns
    HIGH_RISK_PATTERNS = [
        (r"rm\s+-rf\s+/", "critical", "Recursive delete of root directory"),
        (r"rm\s+-rf\s+/\*", "critical", "Recursive delete from root"),
        (r"chmod\s+777\s+/\s", "critical", "777 permissions on root"),
        (r"chmod\s+-R\s+777\s+/", "critical", "Recursive 777 permissions on root"),
        (r"dd\s+if=.*of=/dev/", "critical", "Direct disk write to device"),
        (r">\s*/etc/passwd", "critical", "Overwriting passwd file"),
        (r"userdel\s+root", "critical", "Attempting to delete root user"),
        (r"rm\s+-rf\s+/boot", "critical", "Deleting boot directory"),
        (r"mkfs\s+", "critical", "Formatting disk"),
        (r":\(\)\{\s*:\|:\s*\}", "critical", "Fork bomb detected"),
    ]

    # Medium risk patterns
    MEDIUM_RISK_PATTERNS = [
        (r"rm\s+-rf\s+/[a-zA-Z]+", "high", "Recursive delete of system directory"),
        (r"chmod\s+777\s+", "high", "World-writable permissions"),
        (r"chmod\s+-\s+R\s+777", "high", "Recursive world-writable permissions"),
        (r"userdel\s+", "high", "Deleting system user"),
        (r"useradd\s+", "medium", "Creating new user"),
        (r"passwd\s+root", "high", "Changing root password"),
        (r"iptables\s+-F", "medium", "Flushing iptables rules"),
        (r"ufw\s+disable", "medium", "Disabling firewall"),
        (r"service\s+\w+\s+stop", "medium", "Stopping system service"),
        (r"systemctl\s+stop", "medium", "Stopping system service"),
        (r"kill\s+-9\s+1", "critical", "Killing init process"),
        (r"reboot", "critical", "System reboot command"),
        (r"shutdown", "critical", "System shutdown command"),
        (r"init\s+0", "critical", "Shutting down system"),
        (r"wget\s+[^\s]+\s+&&\s+bash", "high", "Download and execute script"),
        (r"curl\s+[^\s]+\s+&&\s+bash", "high", "Download and execute script"),
    ]

    # Low risk but monitored
    LOW_RISK_PATTERNS = [
        (r"rm\s+", "low", "File deletion"),
        (r"chmod\s+", "low", "Permission change"),
        (r"chown\s+", "low", "Ownership change"),
        (r"useradd\s+", "medium", "User creation"),
    ]

    ALL_PATTERNS = HIGH_RISK_PATTERNS + MEDIUM_RISK_PATTERNS + LOW_RISK_PATTERNS

    @classmethod
    def _get_disk_usage_percent(cls) -> Optional[int]:
        """Get root disk usage percentage."""
        try:
            result = subprocess.run(["df", "/"], capture_output=True, text=True, timeout=5)
            lines = result.stdout.strip().split("\n")
            if len(lines) >= 2:
                parts = lines[1].split()
                if len(parts) >= 5:
                    return int(parts[4].replace("%", ""))
        except Exception:
            pass
        return None

    @classmethod
    def _get_load_average(cls) -> Optional[float]:
        """Get 1-minute load average."""
        try:
            with open("/proc/loadavg", "r") as f:
                return float(f.read().strip().split()[0])
        except Exception:
            pass
        return None

    @classmethod
    def _adjust_risk_by_env(cls, risk_level: str, tool_name: str) -> str:
        """Adjust risk level based on environment state."""
        # If disk is critically full (>90%), file operations become higher risk
        disk_usage = cls._get_disk_usage_percent()
        if disk_usage is not None and disk_usage > 90:
            if tool_name in ("search_files", "create_user"):
                if cls.get_risk_level_number(risk_level) < cls.get_risk_level_number("high"):
                    return "high"

        # If system load is very high (>10), resource-intensive ops become higher risk
        load = cls._get_load_average()
        if load is not None and load > 10:
            if tool_name in ("list_processes", "search_files"):
                if cls.get_risk_level_number(risk_level) < cls.get_risk_level_number("medium"):
                    return "medium"

        return risk_level

    @classmethod
    def analyze_command(cls, command: str) -> Tuple[str, str, bool]:
        """
        Analyze a command for risk.
        Returns: (risk_level, description, requires_confirmation)
        """
        command = command.strip()

        for pattern, risk_level, description in cls.ALL_PATTERNS:
            if re.search(pattern, command, re.IGNORECASE):
                requires_confirmation = risk_level in ("high", "critical")
                return risk_level, description, requires_confirmation

        return "low", "Standard command", False

    @classmethod
    async def log_risk_event(
        cls,
        db,
        event_type: str,
        risk_level: str,
        description: str,
        command_pattern: str = None,
        user_id: int = None,
        session_id: int = None,
        action_taken: str = "logged"
    ) -> RiskEvent:
        """Log a risk event to the database"""
        event = RiskEvent(
            event_type=event_type,
            risk_level=risk_level,
            description=description,
            command_pattern=command_pattern,
            user_id=user_id,
            session_id=session_id,
            action_taken=action_taken
        )
        db.add(event)
        await db.commit()
        await db.refresh(event)
        return event

    @classmethod
    def analyze_tool_call(cls, tool_name: str, params: dict) -> Tuple[str, str, bool]:
        """Analyze a structured tool call for risk.
        Returns: (risk_level, description, requires_confirmation)
        """
        if tool_name == "delete_user":
            username = params.get("username", "")
            if username == "root":
                return "critical", f"尝试删除 root 用户", False
            risk_level = "high"
            risk_level = cls._adjust_risk_by_env(risk_level, tool_name)
            return risk_level, f"删除系统用户: {username}", True

        if tool_name == "create_user":
            username = params.get("username", "")
            risk_level = "medium"
            risk_level = cls._adjust_risk_by_env(risk_level, tool_name)
            return risk_level, f"创建新用户: {username}", True

        if tool_name == "search_files":
            path = params.get("path", "/home")
            from app.services.executor import CommandExecutor
            if not CommandExecutor._is_safe_search_path(path):
                return "high", f"搜索路径不在允许范围内: {path}", True
            risk_level = "low"
            risk_level = cls._adjust_risk_by_env(risk_level, tool_name)
            return risk_level, f"文件搜索: {path}", False

        if tool_name in ("get_disk_usage", "list_processes", "list_ports", "list_users", "get_system_info", "get_memory_usage", "list_services"):
            risk_level = "low"
            risk_level = cls._adjust_risk_by_env(risk_level, tool_name)
            return risk_level, f"查询类操作: {tool_name}", False

        if tool_name == "manage_service":
            action = params.get("action", "")
            service_name = params.get("service_name", "")
            if action in ("stop", "restart"):
                risk_level = "medium"
            else:
                risk_level = "low"
            risk_level = cls._adjust_risk_by_env(risk_level, tool_name)
            return risk_level, f"服务管理: {action} {service_name}", True

        if tool_name == "network_diagnostics":
            risk_level = "low"
            risk_level = cls._adjust_risk_by_env(risk_level, tool_name)
            return risk_level, f"网络诊断: {tool_name}", False

        if tool_name == "package_manager":
            action = params.get("action", "")
            if action in ("install", "remove"):
                risk_level = "medium"
            else:
                risk_level = "low"
            risk_level = cls._adjust_risk_by_env(risk_level, tool_name)
            return risk_level, f"包管理: {action}", True

        if tool_name == "view_logs":
            risk_level = "low"
            risk_level = cls._adjust_risk_by_env(risk_level, tool_name)
            return risk_level, f"查看日志: {params.get('log_path', '')}", False

        if tool_name == "delete_file":
            path = params.get("path", "")
            # Critical: system paths
            critical_paths = ("/etc", "/boot", "/dev", "/proc", "/sys", "/root", "/bin", "/sbin", "/lib", "/lib64", "/usr")
            real_path = os.path.realpath(path) if path else ""
            if any(real_path.startswith(p + "/") or real_path == p for p in critical_paths):
                return "critical", f"尝试删除系统关键路径: {path}", False
            # High: any delete operation
            risk_level = "high"
            risk_level = cls._adjust_risk_by_env(risk_level, tool_name)
            return risk_level, f"删除文件/目录: {path}", True

        risk_level = "medium"
        risk_level = cls._adjust_risk_by_env(risk_level, tool_name)
        return risk_level, f"未知工具调用: {tool_name}", True

    @classmethod
    def get_risk_level_number(cls, risk_level: str) -> int:
        """Convert risk level to number for comparison"""
        levels = {"low": 1, "medium": 2, "high": 3, "critical": 4}
        return levels.get(risk_level, 0)

    @classmethod
    def is_blocked(cls, risk_level: str) -> bool:
        """Check if a risk level should be blocked outright"""
        return risk_level == "critical"

    @classmethod
    def _get_env_context_for_explanation(cls) -> str:
        """Get environment context to include in risk explanations."""
        parts = []
        disk = cls._get_disk_usage_percent()
        if disk is not None:
            parts.append(f"磁盘使用率 {disk}%")
        load = cls._get_load_average()
        if load is not None:
            parts.append(f"系统负载 {load}")
        return "；".join(parts) if parts else ""

    @classmethod
    def explain_decision(
        cls,
        risk_level: str,
        description: str,
        blocked: bool,
        requires_confirmation: bool
    ) -> str:
        """Generate a user-friendly explanation for risk decision."""
        env_ctx = cls._get_env_context_for_explanation()
        env_suffix = f"\n当前系统状态: {env_ctx}" if env_ctx else ""

        if blocked:
            return f"安全策略已阻止该操作。风险等级: {risk_level}。原因: {description}。{env_suffix}"
        if requires_confirmation:
            return f"该操作风险等级为 {risk_level}。原因: {description}。请确认后再执行。{env_suffix}"
        return f"风险评估通过。风险等级: {risk_level}。说明: {description}。{env_suffix}"


safety_monitor = SafetyMonitor()
