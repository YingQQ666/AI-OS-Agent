import json
from typing import Dict, Optional, Any
from app.config import settings

try:
    from openai import AsyncOpenAI
except ImportError:
    AsyncOpenAI = None


class AIClient:
    """Kimi (Moonshot) AI client for natural language processing"""

    def __init__(self):
        self.api_key = settings.MOONSHOT_API_KEY
        self.base_url = settings.MOONSHOT_BASE_URL
        self.conversations: Dict[str, list] = {}

    def _get_client(self):
        if AsyncOpenAI is None:
            raise RuntimeError("openai SDK not installed")
        return AsyncOpenAI(api_key=self.api_key, base_url=self.base_url)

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
        is_error: bool = False
    ) -> str:
        prompt = f"""解释以下 Linux 命令的执行结果：

命令: {command}
结果: {result}
错误: {"是" if is_error else "否"}

请用中文简洁地解释命令执行结果。"""

        if not self.api_key:
            return f"命令执行{'失败' if is_error else '成功'}：{result}"

        try:
            client = self._get_client()
            completion = await client.chat.completions.create(
                model="kimi-k2.6",
                max_tokens=512,
                messages=[
                    {"role": "system", "content": "You are a Linux admin. Explain command results in Chinese."},
                    {"role": "user", "content": prompt}
                ]
            )
            return completion.choices[0].message.content or ""
        except Exception:
            return f"命令执行{'失败' if is_error else '成功'}：{result}"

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
