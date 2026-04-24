import json
import os
import subprocess
from typing import Dict, Optional, Any, List
from app.config import settings

try:
    from openai import AsyncOpenAI
except ImportError:
    AsyncOpenAI = None


def _get_env_context() -> str:
    """Get real-time environment metrics for system prompt injection."""
    context_parts = []

    # Disk usage
    try:
        result = subprocess.run(["df", "-h", "/"], capture_output=True, text=True, timeout=5)
        lines = result.stdout.strip().split("\n")
        if len(lines) >= 2:
            parts = lines[1].split()
            if len(parts) >= 5:
                context_parts.append(f"根磁盘使用率: {parts[4]}")
    except Exception:
        pass

    # Load average
    try:
        with open("/proc/loadavg", "r") as f:
            load = f.read().strip().split()[0]
            context_parts.append(f"系统负载: {load}")
    except Exception:
        pass

    # Current user
    user = os.environ.get("USER", os.environ.get("USERNAME", "unknown"))
    context_parts.append(f"当前用户: {user}")

    # Sudo status
    try:
        result = subprocess.run(["sudo", "-n", "true"], capture_output=True, timeout=5)
        sudo = "有" if result.returncode == 0 else "无"
        context_parts.append(f"免密sudo: {sudo}")
    except Exception:
        pass

    return "\n".join(context_parts)


TOOLS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_disk_usage",
            "description": "获取磁盘使用情况，包括各分区的容量、已用空间、可用空间和挂载点",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "在指定路径下搜索文件或目录，支持按名称模式匹配",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "搜索的起始路径，例如 /home/ubuntu 或 /tmp"
                    },
                    "name_pattern": {
                        "type": "string",
                        "description": "文件名匹配模式，支持通配符，例如 '*.log' 或 'claude_home'"
                    },
                    "max_depth": {
                        "type": "integer",
                        "description": "最大搜索深度，默认 5",
                        "default": 5
                    }
                },
                "required": ["path", "name_pattern"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_processes",
            "description": "列出当前运行的进程，包括 PID、用户、CPU/内存占用和命令",
            "parameters": {
                "type": "object",
                "properties": {
                    "extended": {
                        "type": "boolean",
                        "description": "是否显示扩展信息（CPU、内存占用），默认 false",
                        "default": False
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_ports",
            "description": "查看网络端口监听状态，显示占用端口的进程信息",
            "parameters": {
                "type": "object",
                "properties": {
                    "port": {
                        "type": "integer",
                        "description": "指定要查询的端口号（1-65535），不指定则列出所有端口"
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_users",
            "description": "列出系统中的所有用户",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "create_user",
            "description": "创建一个新系统用户。当用户明确说创建/添加某个用户时，必须调用此工具执行。",
            "parameters": {
                "type": "object",
                "properties": {
                    "username": {
                        "type": "string",
                        "description": "要创建的用户名"
                    },
                    "password": {
                        "type": "string",
                        "description": "用户密码（可选）"
                    }
                },
                "required": ["username"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "delete_user",
            "description": "删除一个系统用户。当用户明确说删除某个用户时，必须调用此工具执行。",
            "parameters": {
                "type": "object",
                "properties": {
                    "username": {
                        "type": "string",
                        "description": "要删除的用户名"
                    }
                },
                "required": ["username"]
            }
        }
    }
]

SYSTEM_PROMPT_WITH_TOOLS = """你是 Kimi，由月之暗面（Moonshot AI）开发的大语言模型。你当前的角色是一个 Linux 服务器智能管理助手，可以调用系统工具来帮助用户完成管理任务。

当前系统环境:
{env_context}

可用工具包括：
- get_disk_usage: 查看磁盘使用情况
- search_files: 搜索文件或目录
- list_processes: 查看进程列表
- list_ports: 查看端口占用
- list_users: 查看系统用户
- create_user: 创建用户（需要确认）
- delete_user: 删除用户（需要确认）

规则：
1. 当用户有明确的系统管理意图时，请调用对应的工具，不要聊天回复
2. 当用户只是聊天或提问时，直接回答，不要调用工具
3. 对于 create_user 和 delete_user 工具，用户说"创建用户 xxx"或"删除用户 xxx"就是明确意图，请直接调用工具，不要先询问确认
4. 所有确认流程由系统自动处理，你不需要在调用工具前让用户确认
5. 对于文件搜索类请求，请尽可能给出准确的 path 和 name_pattern
6. 对于路径中包含 ~ 的请求，请将其解析为 /home/ubuntu 或 /home/<用户名>
7. 如果用户的请求涉及多个步骤，按顺序调用所需工具
8. 如果用户请求不在工具能力范围内，请直接说明"该功能暂不支持"
9. 如果用户说"完整的"、"详细"、"全部"等，且上下文中最近调用了列表类工具（如 list_users、list_processes、list_ports），请再次调用相同工具，不要反问用户 """


class AIClient:
    """Kimi (Moonshot) AI client with tool-calling support"""

    def __init__(self):
        self.api_key = settings.MOONSHOT_API_KEY
        self.base_url = settings.MOONSHOT_BASE_URL
        self.conversations: Dict[str, list] = {}

    def _get_client(self):
        if AsyncOpenAI is None:
            raise RuntimeError("openai SDK not installed")
        return AsyncOpenAI(api_key=self.api_key, base_url=self.base_url)

    async def process_with_tools(
        self,
        session_id: str,
        user_message: str,
        system_prompt: Optional[str] = None,
        images: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """Process user message with tool-calling support.

        Args:
            images: Optional list of base64-encoded image strings.

        Returns one of:
        - {"type": "tool_calls", "tool_calls": [...]}
        - {"type": "chat", "response": "..."}
        - {"type": "error", "error": "..."}
        """
        if not self.api_key:
            return {"type": "error", "error": "API key not configured"}

        if session_id not in self.conversations:
            self.conversations[session_id] = []

        # Load persisted session context from dialogue_manager
        session_context = {}
        try:
            from app.services.dialogue_manager import dialogue_manager
            session_context = await dialogue_manager.get_session_context(session_id)
        except Exception:
            pass

        messages = []
        sp = system_prompt or SYSTEM_PROMPT_WITH_TOOLS.format(env_context=_get_env_context())
        # Append session context to system prompt if available
        if session_context:
            ctx_str = json.dumps(session_context, ensure_ascii=False)
            sp += f"\n\n会话上下文: {ctx_str}"
        messages.append({"role": "system", "content": sp})
        messages.extend(self.conversations[session_id][-10:])

        # Build multimodal user message if images provided
        if images:
            content_parts = []
            for img_b64 in images:
                content_parts.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{img_b64}"}
                })
            content_parts.append({"type": "text", "text": user_message})
            messages.append({"role": "user", "content": content_parts})
        else:
            messages.append({"role": "user", "content": user_message})

        try:
            client = self._get_client()
            completion = await client.chat.completions.create(
                model="kimi-k2.6",
                max_tokens=1024,
                messages=messages,
                tools=TOOLS,
                tool_choice="auto"
            )
            msg = completion.choices[0].message

            # Store user message in history
            self.conversations[session_id].append(
                {"role": "user", "content": user_message}
            )

            if msg.tool_calls:
                tool_calls = []
                for tc in msg.tool_calls:
                    try:
                        args = json.loads(tc.function.arguments)
                    except json.JSONDecodeError:
                        args = {}
                    tool_calls.append({
                        "id": tc.id,
                        "name": tc.function.name,
                        "arguments": args
                    })
                # Store tool call in history using OpenAI-compatible format.
                # The API requires a tool message after assistant tool_calls.
                self.conversations[session_id].append({
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments
                            }
                        }
                        for tc in msg.tool_calls
                    ]
                })
                # Add a synthetic tool result message to satisfy API constraints
                self.conversations[session_id].append({
                    "role": "tool",
                    "tool_call_id": msg.tool_calls[0].id,
                    "content": "工具已执行，结果将单独发送给用户。"
                })
                return {"type": "tool_calls", "tool_calls": tool_calls}

            response_text = msg.content or ""
            # Store assistant response in conversation history
            self.conversations[session_id].append(
                {"role": "assistant", "content": response_text}
            )
            return {"type": "chat", "response": response_text}

        except Exception as e:
            return {"type": "error", "error": str(e)}

    async def chat(
        self,
        session_id: str,
        user_message: str,
        system_prompt: Optional[str] = None
    ) -> Dict[str, Any]:
        if session_id not in self.conversations:
            self.conversations[session_id] = []

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})

        history = self.conversations[session_id][-10:]
        messages.extend(history)
        messages.append({"role": "user", "content": user_message})

        if not self.api_key:
            return {
                "success": False,
                "error": "MOONSHOT_API_KEY not configured",
                "response": "AI 服务未配置，请检查 MOONSHOT_API_KEY"
            }

        try:
            client = self._get_client()
            completion = await client.chat.completions.create(
                model="kimi-k2.6",
                max_tokens=1024,
                messages=messages
            )
            response_text = completion.choices[0].message.content or ""

            self.conversations[session_id].append(
                {"role": "user", "content": user_message}
            )
            self.conversations[session_id].append(
                {"role": "assistant", "content": response_text}
            )

            return {
                "success": True,
                "response": response_text,
                "usage": {
                    "input_tokens": completion.usage.prompt_tokens if completion.usage else 0
                }
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "response": f"AI 服务错误: {str(e)}"
            }

    async def natural_language_to_command(
        self,
        nl_instruction: str,
        context: Optional[Dict] = None
    ) -> Dict[str, Any]:
        prompt = f"""你是一个 Linux 系统管理员助手。将用户的自然语言指令转换为 Linux 命令。

用户指令: {nl_instruction}

请根据以下上下文（如果有）：
{json.dumps(context or {}, ensure_ascii=False)}

规则：
1. 只转换合理的系统管理命令
2. 危险命令（如 rm -rf /）不要转换，直接拒绝
3. 返回格式必须是 JSON：{{"command": "实际命令", "description": "命令描述", "risk_level": "low/medium/high"}}

只返回 JSON，不要有其他内容。"""

        if not self.api_key:
            return {
                "success": False,
                "error": "API key not configured",
                "command": None
            }

        try:
            client = self._get_client()
            completion = await client.chat.completions.create(
                model="kimi-k2.6",
                max_tokens=256,
                messages=[
                    {"role": "system", "content": "You are a Linux system admin. Convert user requests to commands. Return JSON only."},
                    {"role": "user", "content": prompt}
                ]
            )
            response_text = completion.choices[0].message.content or ""

            try:
                cmd_data = json.loads(response_text)
                return {
                    "success": True,
                    "command": cmd_data.get("command"),
                    "description": cmd_data.get("description"),
                    "risk_level": cmd_data.get("risk_level", "low")
                }
            except json.JSONDecodeError:
                return {
                    "success": False,
                    "error": "Failed to parse command",
                    "raw": response_text
                }
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def explain_result(
        self,
        command: str,
        result: str,
        is_error: bool = False,
        session_id: Optional[str] = None
    ) -> str:
        # Truncate very long results to avoid token limits
        max_result_len = 800
        display_result = result if len(result) <= max_result_len else result[:max_result_len] + "\n... (结果已截断)"

        # Build conversation context if session_id provided
        context_str = ""
        if session_id and session_id in self.conversations:
            history = self.conversations[session_id][-6:]  # Last 3 exchanges
            if history:
                context_parts = []
                for msg in history:
                    role = "用户" if msg["role"] == "user" else "助手"
                    content = msg["content"][:150] + "..." if len(msg["content"]) > 150 else msg["content"]
                    context_parts.append(f"{role}: {content}")
                context_str = "\n".join(context_parts)

        prompt = f"你是一位Linux系统管理员。请根据以下命令执行结果，用通俗易懂的中文回答用户。"
        if context_str:
            prompt += f"\n\n最近对话上下文：\n{context_str}"
        prompt += f"\n\n当前命令: {command}\n执行结果:\n{display_result}\n\n请结合上下文回答（不要重复原始数据，列表类给出具体名称）："

        if is_error:
            prompt = f"你是一位Linux系统管理员。请解释以下命令为什么执行失败，用通俗易懂的中文回答。\n\n命令: {command}\n错误信息:\n{display_result}\n\n请直接给出解释。"

        print(f"[DEBUG] explain_result prompt length: {len(prompt)}, result length: {len(result)}")

        if not self.api_key:
            return f"命令执行{'失败' if is_error else '成功'}：{result}"

        try:
            client = self._get_client()
            print(f"[DEBUG] explain_result calling AI for command: {command[:50]}")
            completion = await client.chat.completions.create(
                model="kimi-k2.6",
                max_tokens=512,
                messages=[
                    {"role": "system", "content": "你是一个Linux系统管理员助手，擅长用简短的中文解释命令执行结果，并能结合对话上下文回答。"},
                    {"role": "user", "content": prompt}
                ]
            )
            content = completion.choices[0].message.content
            print(f"[DEBUG] AI response: {repr(content[:100]) if content else 'EMPTY'}")
            if content and content.strip():
                return content.strip()
            print("[DEBUG] AI returned empty content, using fallback")
            return f"命令执行{'失败' if is_error else '成功'}，结果如下：\n{result}"
        except Exception as e:
            print(f"[DEBUG] explain_result exception: {e}")
            import traceback
            traceback.print_exc()
            return f"命令执行{'失败' if is_error else '成功'}：{result}"

    def add_exchange(self, session_id: str, user_message: str, assistant_message: str) -> None:
        if session_id not in self.conversations:
            self.conversations[session_id] = []
        self.conversations[session_id].append({"role": "user", "content": user_message})
        self.conversations[session_id].append({"role": "assistant", "content": assistant_message})

    def clear_context(self, session_id: str):
        if session_id in self.conversations:
            del self.conversations[session_id]

    def get_context_summary(self, session_id: str) -> str:
        if session_id not in self.conversations:
            return ""
        return f"共 {len(self.conversations[session_id])} 条消息"

    def _rule_based_convert(self, nl: str) -> Optional[Dict[str, Any]]:
        nl_lower = nl.lower().strip()

        if any(k in nl_lower for k in ["进程", "程序", "process"]):
            if any(k in nl_lower for k in ["查看", "列出", "列表"]):
                return {"success": True, "command": "ps -ef", "description": "显示进程列表", "risk_level": "low"}

        if any(k in nl_lower for k in ["端口", "port"]):
            if any(k in nl_lower for k in ["查看", "列出", "列表"]):
                return {"success": True, "command": "lsof -i", "description": "显示端口监听状态", "risk_level": "low"}

        if any(k in nl_lower for k in ["用户", "user"]):
            if any(k in nl_lower for k in ["列出", "列表", "查看"]):
                return {"success": True, "command": "cut -d: -f1 /etc/passwd", "description": "列出用户", "risk_level": "low"}
            if any(k in nl_lower for k in ["创建", "新增"]):
                import re
                m = re.search(r'用户[:：]\s*(\w+)', nl)
                username = m.group(1) if m else "newuser"
                return {"success": True, "command": f"useradd {username}", "description": f"创建用户{username}", "risk_level": "medium"}
            if any(k in nl_lower for k in ["删除"]):
                import re
                m = re.search(r'用户[:：]\s*(\w+)', nl)
                username = m.group(1) if m else None
                if username:
                    return {"success": True, "command": f"userdel {username}", "description": f"删除用户{username}", "risk_level": "high"}

        if any(k in nl_lower for k in ["磁盘", "硬盘", "存储", "disk", "space"]):
            if any(k in nl_lower for k in ["使用", "情况", "usage"]):
                return {"success": True, "command": "df -h", "description": "显示磁盘使用情况", "risk_level": "low"}

        if any(k in nl_lower for k in ["搜索", "查找", "找", "找到", "search", "find"]):
            if any(k in nl_lower for k in ["文件", "目录", "folder", "file"]):
                import re
                patterns = [r'名为(.+?)[的]?', r'名字(.+?)[的]?', r'叫(.+?)[的]?', r'"(.+?)"', r"'([^']+)'", r'([a-zA-Z0-9_-]+)目录', r'([a-zA-Z0-9_-]+)文件夹', r'([a-zA-Z0-9_-]+)文件']
                filename = "*"
                for pat in patterns:
                    m = re.search(pat, nl)
                    if m:
                        filename = m.group(1).strip()
                        if filename and filename not in ["文件", "目录", "文件夹"]:
                            break
                search_type = "d" if "目录" in nl_lower else "f"
                return {"success": True, "command": f"find /home -maxdepth 5 -name '{filename}' -type {search_type}",
                        "description": f"搜索{filename}", "risk_level": "medium"}

        if any(k in nl_lower for k in ["查看文件", "列出文件", "列表文件", "当前目录", "ls", "list files", "list files in current"]):
            if any(k in nl_lower for k in ["当前", "现在", "此", "current"]):
                return {"success": True, "command": "ls -la", "description": "列出当前目录文件", "risk_level": "low"}
            return {"success": True, "command": "ls -la", "description": "列出目录文件", "risk_level": "low"}

        if any(k in nl_lower for k in ["系统信息", "系统版本", "system info"]):
            return {"success": True, "command": "uname -a", "description": "显示系统信息", "risk_level": "low"}

        if any(k in nl_lower for k in ["内存", "memory", "mem"]):
            return {"success": True, "command": "free -h", "description": "显示内存使用情况", "risk_level": "low"}

        if any(k in nl_lower for k in ["cpu", "处理器"]):
            return {"success": True, "command": "uptime", "description": "显示系统负载情况", "risk_level": "low"}

        return None


ai_client = AIClient()
