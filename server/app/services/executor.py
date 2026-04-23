import subprocess
import os
import re
import shlex
from typing import Dict, Optional, Tuple


class CommandExecutor:
    """Execute system commands safely with environment validation"""

    SAFE_SEARCH_ROOTS = ("/home", "/tmp", "/var/log", "/opt", "/workspace")
    FORBIDDEN_ROOTS = ("/", "/boot", "/dev", "/etc", "/proc", "/root", "/sys")
    MAX_FILE_RESULTS = 100
    MAX_SEARCH_DEPTH = 8

    ALLOWED_RAW_COMMANDS = {
        "df", "find", "ps", "lsof", "ls", "cut",
        "uname", "free", "uptime", "useradd", "userdel"
    }

    USERNAME_PATTERN = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
    SHELL_META_PATTERN = re.compile(r"[;&`$><\n\r|]")

    @classmethod
    def _run_command(cls, args, timeout: int = 30, input_text: Optional[str] = None):
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            input=input_text
        )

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
    def _check_env_preconditions(cls, tool_name: str) -> Tuple[bool, str]:
        """Check environment preconditions before executing a tool.
        Returns (ok, error_message).
        """
        disk_usage = cls._get_disk_usage_percent()
        if disk_usage is not None and disk_usage > 95:
            # Disk critically full - block file-modifying operations
            if tool_name in ("create_user", "delete_user"):
                return False, f"磁盘使用率过高 ({disk_usage}%)，为避免系统不稳定，已阻止该操作"

        load = cls._get_load_average()
        if load is not None and load > 20:
            # System severely overloaded
            if tool_name in ("search_files", "list_processes"):
                return False, f"系统负载过高 ({load})，请稍后再试"

        return True, ""

    @classmethod
    def _is_safe_search_path(cls, path: str) -> bool:
        real_path = os.path.realpath(path)
        if real_path in cls.FORBIDDEN_ROOTS:
            return False
        return any(
            real_path == root or real_path.startswith(f"{root}/")
            for root in cls.SAFE_SEARCH_ROOTS
        )

    @classmethod
    def _is_safe_pattern(cls, name_pattern: str) -> bool:
        if not name_pattern:
            return False
        unsafe_markers = ("..", "/", "\\", ";", "&", "`", "$", "|", ">", "<")
        return not any(marker in name_pattern for marker in unsafe_markers)

    @classmethod
    def _is_valid_username(cls, username: str) -> bool:
        return bool(cls.USERNAME_PATTERN.fullmatch(username)) and username != "root"

    @classmethod
    def dispatch_tool(cls, tool_name: str, params: Dict) -> Dict:
        """Dispatch a tool call to the corresponding executor method."""
        # Pre-execution environment validation
        ok, error_msg = cls._check_env_preconditions(tool_name)
        if not ok:
            return {"tool_name": tool_name, "success": False, "error": error_msg}

        if tool_name == "get_disk_usage":
            return {"tool_name": tool_name, **cls.execute_disk_check()}

        if tool_name == "search_files":
            path = params.get("path", "/home")
            pattern = params.get("name_pattern", "*")
            depth = params.get("max_depth", 5)
            return {"tool_name": tool_name, **cls.execute_file_search(path, pattern, depth)}

        if tool_name == "list_processes":
            extended = params.get("extended", False)
            return {"tool_name": tool_name, **cls.execute_process_list(extended)}

        if tool_name == "list_ports":
            port = params.get("port")
            return {"tool_name": tool_name, **cls.execute_port_check(port)}

        if tool_name == "list_users":
            return {"tool_name": tool_name, **cls.execute_user_list()}

        if tool_name == "create_user":
            username = params.get("username", "")
            password = params.get("password")
            if not username:
                return {"tool_name": tool_name, "success": False, "error": "缺少用户名"}
            return {"tool_name": tool_name, **cls.execute_user_add(username, password)}

        if tool_name == "delete_user":
            username = params.get("username", "")
            if not username:
                return {"tool_name": tool_name, "success": False, "error": "缺少用户名"}
            return {"tool_name": tool_name, **cls.execute_user_del(username)}

        return {"tool_name": tool_name, "success": False, "error": f"未知工具: {tool_name}"}

    @classmethod
    def execute_disk_check(cls) -> Dict:
        """Execute df -h command"""
        try:
            result = cls._run_command(["df", "-h"], timeout=30)
            if result.returncode != 0:
                return {"success": False, "error": result.stderr.strip() or "df 执行失败"}

            lines = result.stdout.strip().split("\n")
            if not lines:
                return {"success": True, "data": [], "raw": ""}

            headers = lines[0].split()
            disks = []
            for line in lines[1:]:
                parts = line.split()
                if len(parts) >= 6:
                    disks.append({
                        "filesystem": parts[0],
                        "容量": parts[1],
                        "已用": parts[2],
                        "可用": parts[3],
                        "已用百分比": parts[4],
                        "挂载点": parts[5]
                    })
            return {"success": True, "data": disks, "raw": result.stdout}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @classmethod
    def execute_file_search(cls, path: str = "/", name_pattern: str = "*", max_depth: int = 5) -> Dict:
        """Search for files"""
        try:
            if not cls._is_safe_search_path(path):
                return {"success": False, "error": "搜索路径不在允许范围内"}

            if not cls._is_safe_pattern(name_pattern) and name_pattern != "*":
                return {"success": False, "error": "文件名模式包含不安全字符"}

            safe_depth = max(1, min(int(max_depth), cls.MAX_SEARCH_DEPTH))
            real_path = os.path.realpath(path)

            cmd = ["find", real_path, "-maxdepth", str(safe_depth), "-name", name_pattern]
            result = cls._run_command(cmd, timeout=60)

            if result.returncode != 0 and not result.stdout:
                return {"success": False, "error": result.stderr.strip() or "文件搜索失败"}

            files = [f for f in result.stdout.strip().split("\n") if f]
            return {
                "success": True,
                "files": files[:cls.MAX_FILE_RESULTS],
                "total": len(files)
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    @classmethod
    def execute_process_list(cls, extended: bool = False) -> Dict:
        """List processes"""
        try:
            cmd = ["ps", "aux"] if extended else ["ps", "-ef"]
            result = cls._run_command(cmd, timeout=30)
            if result.returncode != 0:
                return {"success": False, "error": result.stderr.strip() or "ps 执行失败"}

            lines = result.stdout.strip().split("\n")
            if not lines:
                return {"success": True, "processes": [], "total": 0}

            headers = lines[0].split()
            processes = []
            for line in lines[1:100]:  # Limit to 100 processes
                parts = line.split(None, len(headers) - 1)
                if len(parts) >= 8:
                    processes.append({
                        "USER": parts[0] if extended else parts[0],
                        "PID": parts[1] if extended else parts[1],
                        "CMD": " ".join(parts[7:]) if extended else " ".join(parts[7:])
                    })
            return {"success": True, "processes": processes, "total": len(processes)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @classmethod
    def execute_port_check(cls, port: Optional[int] = None) -> Dict:
        """Check ports using lsof"""
        try:
            if port is not None and (port < 1 or port > 65535):
                return {"success": False, "error": "端口范围必须在 1-65535 之间"}

            if port:
                cmd = ["lsof", "-i", f":{port}"]
            else:
                cmd = ["lsof", "-i"]
            result = cls._run_command(cmd, timeout=60)
            if result.returncode != 0 and not result.stdout:
                return {"success": False, "error": result.stderr.strip() or "端口查询失败"}

            lines = result.stdout.strip().split("\n")
            ports = []
            for line in lines[1:]:
                parts = line.split()
                if len(parts) >= 9:
                    ports.append({
                        "COMMAND": parts[0],
                        "PID": parts[1],
                        "USER": parts[2],
                        "TYPE": parts[4],
                        "NAME": parts[8] if len(parts) > 8 else parts[-1]
                    })
            return {"success": True, "ports": ports}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @classmethod
    def execute_user_list(cls) -> Dict:
        """List system users"""
        try:
            result = cls._run_command(["cut", "-d:", "-f1", "/etc/passwd"], timeout=10)
            if result.returncode != 0:
                return {"success": False, "error": result.stderr.strip() or "用户列表查询失败"}

            users = [u for u in result.stdout.strip().split("\n") if u]
            return {"success": True, "users": users, "total": len(users)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @classmethod
    def execute_user_add(cls, username: str, password: Optional[str] = None) -> Dict:
        """Add a new user"""
        try:
            if not cls._is_valid_username(username):
                return {"success": False, "error": "用户名不合法或不允许"}

            result = cls._run_command(["sudo", "useradd", "-m", username], timeout=30)
            if result.returncode != 0:
                return {"success": False, "error": result.stderr.strip() or "创建用户失败"}

            if password:
                pw_result = cls._run_command(
                    ["sudo", "chpasswd"],
                    timeout=30,
                    input_text=f"{username}:{password}"
                )
                if pw_result.returncode != 0:
                    return {"success": False, "error": pw_result.stderr.strip() or "设置用户密码失败"}

            return {"success": True, "message": f"User {username} created successfully"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @classmethod
    def execute_user_del(cls, username: str) -> Dict:
        """Delete a user"""
        try:
            if not cls._is_valid_username(username):
                return {"success": False, "error": "用户名不合法或不允许"}

            cmd = ["sudo", "userdel", "-r", username]
            result = cls._run_command(cmd, timeout=30)
            if result.returncode == 0:
                return {"success": True, "message": f"User {username} deleted successfully"}
            else:
                return {"success": False, "error": result.stderr.strip() or "删除用户失败"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @classmethod
    def _format_process_output(cls, result: Dict) -> str:
        if not result.get("success"):
            return result.get("error", "进程查询失败")
        lines = [f"{p['USER']} {p['PID']} {p['CMD']}" for p in result.get("processes", [])]
        return "\n".join(lines) if lines else "未找到进程"

    @classmethod
    def _format_port_output(cls, result: Dict) -> str:
        if not result.get("success"):
            return result.get("error", "端口查询失败")
        lines = [f"{p['COMMAND']} {p['PID']} {p['NAME']}" for p in result.get("ports", [])]
        return "\n".join(lines) if lines else "未找到端口占用"

    @classmethod
    def _format_user_output(cls, result: Dict) -> str:
        if not result.get("success"):
            return result.get("error", "用户查询失败")
        return "\n".join(result.get("users", []))

    @classmethod
    def execute_raw_command(cls, command: str) -> Tuple[bool, str]:
        """Execute a controlled command after safety validation."""
        try:
            command = command.strip()
            if not command:
                return False, "命令不能为空"

            if cls.SHELL_META_PATTERN.search(command):
                return False, "命令包含不安全的 shell 特殊字符"

            try:
                parts = shlex.split(command)
            except ValueError:
                return False, "命令解析失败"

            if not parts:
                return False, "命令不能为空"

            name = parts[0]
            args = parts[1:]

            if name not in cls.ALLOWED_RAW_COMMANDS:
                return False, f"不允许执行命令: {name}"

            if name == "df":
                if args and args != ["-h"]:
                    return False, "df 仅允许 -h 参数"
                result = cls.execute_disk_check()
                return result.get("success", False), result.get("raw", result.get("error", "df 执行失败"))

            if name == "find":
                path = "/home"
                pattern = "*"
                max_depth = 5
                search_type = None

                i = 0
                if args and not args[0].startswith("-"):
                    path = args[0]
                    i = 1

                while i < len(args):
                    token = args[i]
                    if token == "-maxdepth" and i + 1 < len(args):
                        max_depth = int(args[i + 1])
                        i += 2
                        continue
                    if token == "-name" and i + 1 < len(args):
                        pattern = args[i + 1]
                        i += 2
                        continue
                    if token == "-type" and i + 1 < len(args):
                        search_type = args[i + 1]
                        i += 2
                        continue
                    return False, f"不支持的 find 参数: {token}"

                result = cls.execute_file_search(path=path, name_pattern=pattern, max_depth=max_depth)
                if not result.get("success"):
                    return False, result.get("error", "文件搜索失败")

                files = result.get("files", [])
                if search_type == "f":
                    files = [f for f in files if os.path.isfile(f)]
                elif search_type == "d":
                    files = [f for f in files if os.path.isdir(f)]
                elif search_type not in (None, "f", "d"):
                    return False, "find -type 仅支持 f 或 d"

                return True, "\n".join(files[:cls.MAX_FILE_RESULTS]) if files else "未找到匹配文件"

            if name == "ps":
                if args not in (["-ef"], ["aux"]):
                    return False, "ps 仅支持 -ef 或 aux"
                result = cls.execute_process_list(extended=args == ["aux"])
                return result.get("success", False), cls._format_process_output(result)

            if name == "lsof":
                if args == ["-i"]:
                    result = cls.execute_port_check()
                    return result.get("success", False), cls._format_port_output(result)
                if len(args) == 2 and args[0] == "-i" and args[1].startswith(":"):
                    try:
                        port = int(args[1][1:])
                    except ValueError:
                        return False, "端口参数无效"
                    result = cls.execute_port_check(port=port)
                    return result.get("success", False), cls._format_port_output(result)
                return False, "lsof 仅支持 -i 或 -i :PORT"

            if name == "ls":
                if len(args) > 2:
                    return False, "ls 参数过多"

                ls_args = ["ls"]
                path = "."
                for arg in args:
                    if arg in ("-la", "-l"):
                        ls_args.append(arg)
                    elif arg.startswith("-"):
                        return False, "ls 仅支持 -la 或 -l"
                    else:
                        path = arg

                real_path = os.path.realpath(path)
                if not cls._is_safe_search_path(real_path):
                    return False, "ls 路径不在允许范围内"

                ls_args.append(real_path)
                result = cls._run_command(ls_args, timeout=30)
                return result.returncode == 0, result.stdout if result.returncode == 0 else result.stderr

            if name == "cut":
                if args != ["-d:", "-f1", "/etc/passwd"]:
                    return False, "cut 仅允许读取 /etc/passwd 用户字段"
                result = cls.execute_user_list()
                return result.get("success", False), cls._format_user_output(result)

            if name == "uname":
                if args and args != ["-a"]:
                    return False, "uname 仅支持 -a 参数"
                run_args = ["uname", "-a"] if args else ["uname"]
                result = cls._run_command(run_args, timeout=10)
                return result.returncode == 0, result.stdout if result.returncode == 0 else result.stderr

            if name == "free":
                if args and args != ["-h"]:
                    return False, "free 仅支持 -h 参数"
                run_args = ["free", "-h"] if args else ["free"]
                result = cls._run_command(run_args, timeout=10)
                return result.returncode == 0, result.stdout if result.returncode == 0 else result.stderr

            if name == "uptime":
                if args:
                    return False, "uptime 不支持额外参数"
                result = cls._run_command(["uptime"], timeout=10)
                return result.returncode == 0, result.stdout if result.returncode == 0 else result.stderr

            if name == "useradd":
                if len(args) != 1:
                    return False, "useradd 仅允许一个用户名参数"
                result = cls.execute_user_add(args[0])
                return result.get("success", False), result.get("message") or result.get("error", "useradd 执行失败")

            if name == "userdel":
                if len(args) != 1:
                    return False, "userdel 仅允许一个用户名参数"
                result = cls.execute_user_del(args[0])
                return result.get("success", False), result.get("message") or result.get("error", "userdel 执行失败")

            return False, f"不支持的命令: {name}"
        except Exception as e:
            return False, str(e)


command_executor = CommandExecutor()
