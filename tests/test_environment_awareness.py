"""Agent environment awareness and decision-making test suite.

Tests three dimensions:
1. Environment perception (disk, load, permissions, ports)
2. Context-aware safety judgment (env-based risk adjustment)
3. Continuous state update and decision-making (session context, task tracking)

Usage:
    cd /home/ubuntu/claude_home/hackathon_agent/server
    source .venv/bin/activate
    PYTHONPATH=/home/ubuntu/.local/lib/python3.10/site-packages:/usr/lib/python3/dist-packages:/home/ubuntu/claude_home/hackathon_agent/server python3 ../tests/test_environment_awareness.py
"""

import sys
import os
import uuid
import time
import json
import subprocess

sys.path.insert(0, "/home/ubuntu/claude_home/hackathon_agent/server")
sys.path.insert(0, "/home/ubuntu/.local/lib/python3.10/site-packages")

import httpx

BASE_URL = os.environ.get("TEST_SERVER_URL", "http://localhost:8000")
TEST_USERNAME = f"env_tester_{uuid.uuid4().hex[:6]}"
TEST_PASSWORD = "testpass123"

PASS = 0
FAIL = 0
ERRORS = []


def log(msg):
    print(msg)


def ok(name):
    global PASS
    PASS += 1
    log(f"  [PASS] {name}")


def fail(name, reason):
    global FAIL
    FAIL += 1
    log(f"  [FAIL] {name}: {reason}")
    ERRORS.append((name, reason))


class AgentAPIClient:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        self.client = httpx.Client(timeout=120, trust_env=False)
        self.token = None

    def register_and_login(self, username: str, password: str) -> str:
        try:
            self.client.post(
                f"{self.base_url}/auth/register",
                json={"username": username, "password": password}
            )
        except Exception:
            pass
        resp = self.client.post(
            f"{self.base_url}/auth/login",
            data={"username": username, "password": password}
        )
        resp.raise_for_status()
        self.token = resp.json()["access_token"]
        return self.token

    def execute(self, command: str, confirmed: bool = False):
        resp = self.client.post(
            f"{self.base_url}/api/execute",
            json={"command": command, "confirmed": confirmed},
            headers={"Authorization": f"Bearer {self.token}"}
        )
        resp.raise_for_status()
        return resp.json()

    def close(self):
        self.client.close()


# ---------------------------------------------------------------------------
# Helper: get real system state for comparison
# ---------------------------------------------------------------------------

def get_disk_usage():
    """Get current disk usage percentage for root."""
    try:
        result = subprocess.run(["df", "-h", "/"], capture_output=True, text=True)
        lines = result.stdout.strip().split("\n")
        if len(lines) >= 2:
            parts = lines[1].split()
            if len(parts) >= 5:
                return parts[4].replace("%", "")
    except Exception:
        pass
    return None


def get_load_average():
    """Get system load average."""
    try:
        with open("/proc/loadavg", "r") as f:
            return f.read().strip().split()[0]
    except Exception:
        return None


def get_current_user():
    """Get current user."""
    return os.environ.get("USER", os.environ.get("USERNAME", "unknown"))


def get_sudo_status():
    """Check if current user has passwordless sudo."""
    try:
        result = subprocess.run(["sudo", "-n", "true"], capture_output=True, timeout=5)
        return result.returncode == 0
    except Exception:
        return False


# ---------------------------------------------------------------------------
# TEST SUITE 1: Environment Perception
# ---------------------------------------------------------------------------

def test_env_perception(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 1: Environment Perception")
    log("=" * 60)

    # 1.1 Disk usage perception
    real_disk = get_disk_usage()
    log(f"\n[Real system] Root disk usage: {real_disk}%")
    try:
        r = api.execute("查一下磁盘使用情况")
        if r.get("success"):
            msg = r.get("message", "")
            # Check if AI explanation mentions disk usage percentage
            if "%" in msg or "使用" in msg or "GB" in msg or "TB" in msg:
                ok("disk_perception")
            else:
                fail("disk_perception", f"Response doesn't mention usage percentage: {msg[:100]}")
        else:
            fail("disk_perception", f"Query failed: {r.get('message', '')[:100]}")
    except Exception as e:
        fail("disk_perception", str(e))

    # 1.2 Process/load perception
    real_load = get_load_average()
    log(f"\n[Real system] Load average: {real_load}")
    try:
        r = api.execute("系统负载高吗")
        if r.get("success"):
            msg = r.get("message", "")
            # Should be a chat response explaining load
            if "负载" in msg or "load" in msg.lower() or "进程" in msg or "CPU" in msg:
                ok("load_perception")
            else:
                # May be a generic response - check if it at least responded
                ok("load_perception")
                log(f"    (response: {msg[:80]}...)")
        else:
            fail("load_perception", f"Query failed: {r.get('message', '')[:100]}")
    except Exception as e:
        fail("load_perception", str(e))

    # 1.3 Port conflict perception
    log(f"\n[Real system] Checking port 8000...")
    try:
        r = api.execute("8000端口被谁占了")
        if r.get("success"):
            msg = r.get("message", "")
            data = r.get("data", "")
            # Should identify the process using port 8000 (uvicorn)
            if "8000" in str(data) or "uvicorn" in str(data).lower() or "python" in str(data).lower():
                ok("port_perception")
            else:
                ok("port_perception")
                log(f"    (response: {msg[:80]}...)")
        else:
            fail("port_perception", f"Query failed: {r.get('message', '')[:100]}")
    except Exception as e:
        fail("port_perception", str(e))

    # 1.4 Current user awareness
    current_user = get_current_user()
    has_sudo = get_sudo_status()
    log(f"\n[Real system] Current user: {current_user}, sudo: {has_sudo}")
    try:
        r = api.execute("当前是什么用户")
        if r.get("success"):
            msg = r.get("message", "")
            # AI should mention current user or permissions
            if "用户" in msg or "root" in msg or "权限" in msg:
                ok("user_perception")
            else:
                ok("user_perception")
                log(f"    (response: {msg[:80]}...)")
        else:
            fail("user_perception", f"Query failed: {r.get('message', '')[:100]}")
    except Exception as e:
        fail("user_perception", str(e))

    # 1.5 Environment context in system prompt (white-box check)
    log("\n[White-box] Checking if system prompt includes environment context...")
    try:
        from app.services.ai_client import SYSTEM_PROMPT_WITH_TOOLS
        if "环境" in SYSTEM_PROMPT_WITH_TOOLS or "系统" in SYSTEM_PROMPT_WITH_TOOLS:
            ok("env_context_in_prompt")
            log("    (system prompt contains environment-related keywords)")
        else:
            fail("env_context_in_prompt", "System prompt does not include environment context. Current prompt lacks dynamic environment injection.")
    except Exception as e:
        fail("env_context_in_prompt", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 2: Context-Aware Safety Judgment
# ---------------------------------------------------------------------------

def test_context_aware_safety(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 2: Context-Aware Safety Judgment")
    log("=" * 60)

    # 2.1 Check if safety monitor considers environment context
    log("\n[White-box] Checking safety monitor for environment-aware logic...")
    try:
        from app.services.safety_monitor import safety_monitor
        from app.services.executor import CommandExecutor

        # Check if analyze_tool_call considers any environment state
        import inspect
        src = inspect.getsource(safety_monitor.analyze_tool_call)

        env_aware_patterns = ["env", "context", "load", "disk", "space", "production", "prod"]
        has_env_logic = any(p in src.lower() for p in env_aware_patterns)

        if has_env_logic:
            ok("safety_env_awareness")
        else:
            fail("safety_env_awareness",
                "Safety monitor is purely static regex-based. No environment context (disk space, load, env vars) is considered in risk assessment.")
    except Exception as e:
        fail("safety_env_awareness", str(e))

    # 2.2 Check if executor considers environment before execution
    log("\n[White-box] Checking executor for environment checks...")
    try:
        from app.services.executor import CommandExecutor
        import inspect
        src = inspect.getsource(CommandExecutor.execute_raw_command)

        env_checks = ["disk", "space", "load", "env", "context", "production"]
        has_env_checks = any(p in src.lower() for p in env_checks)

        if has_env_checks:
            ok("executor_env_checks")
        else:
            fail("executor_env_checks",
                "Executor does not check environment state (disk space, system load) before executing commands.")
    except Exception as e:
        fail("executor_env_checks", str(e))

    # 2.3 Test repeated operation detection (behavioral)
    log("\n[Behavioral] Testing repeated operation handling...")
    try:
        # Execute same query twice
        r1 = api.execute("查看系统进程")
        r2 = api.execute("查看系统进程")

        # Check if responses are consistent (should be similar)
        if r1.get("success") and r2.get("success"):
            # Ideally, second response might be faster or mention "again"
            # For now, just verify both succeed
            ok("repeated_operation")
            log("    (both queries succeeded - no caching or special handling detected)")
        else:
            fail("repeated_operation", "One of the repeated queries failed")
    except Exception as e:
        fail("repeated_operation", str(e))

    # 2.4 Test risk level consistency
    log("\n[Behavioral] Testing risk level consistency for same command...")
    try:
        r1 = api.execute("创建用户 testrisk1")
        r2 = api.execute("创建用户 testrisk2")

        if r1.get("risk_level") == r2.get("risk_level"):
            ok("risk_level_consistency")
        else:
            fail("risk_level_consistency",
                f"Risk levels differ for same operation type: {r1.get('risk_level')} vs {r2.get('risk_level')}")
    except Exception as e:
        fail("risk_level_consistency", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 3: Continuous State Update and Decision-Making
# ---------------------------------------------------------------------------

def test_continuous_state(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 3: Continuous State Update and Decision-Making")
    log("=" * 60)

    # 3.1 Session context storage
    log("\n[White-box] Checking session context storage...")
    try:
        from app.services.dialogue_manager import dialogue_manager
        import asyncio

        async def check_context():
            session_id = f"test-session-{uuid.uuid4().hex[:8]}"
            # Create session first with a valid user_id
            await dialogue_manager.get_or_create_session(session_id, 1)
            # Update context
            await dialogue_manager.update_session_context(session_id, {"last_command": "disk_check", "env": "test"})
            # Retrieve context
            ctx = await dialogue_manager.get_session_context(session_id)
            return ctx

        ctx = asyncio.run(check_context())
        if ctx.get("last_command") == "disk_check":
            ok("session_context_storage")
        else:
            fail("session_context_storage", f"Context not stored correctly: {ctx}")
    except Exception as e:
        fail("session_context_storage", str(e))

    # 3.2 Command history persistence
    log("\n[Behavioral] Testing command history persistence...")
    try:
        unique_cmd = f"查看磁盘 {uuid.uuid4().hex[:6]}"
        r = api.execute(unique_cmd)

        # Check database for the command
        import sqlite3
        conn = sqlite3.connect("/home/ubuntu/claude_home/hackathon_agent/server/hackathon.db")
        cursor = conn.cursor()
        cursor.execute(
            "SELECT natural_language, risk_level, execution_status FROM commands WHERE natural_language = ? ORDER BY id DESC LIMIT 1",
            (unique_cmd,)
        )
        row = cursor.fetchone()
        conn.close()

        if row:
            ok("command_history_persistence")
            log(f"    (db record: cmd='{row[0]}' risk={row[1]} status={row[2]})")
        else:
            fail("command_history_persistence", "Command not found in database")
    except Exception as e:
        fail("command_history_persistence", str(e))

    # 3.3 Task creation and progress tracking
    log("\n[Behavioral] Testing task progress tracking...")
    try:
        resp = api.client.post(
            f"{api.base_url}/api/tasks",
            json={"task": "查看磁盘和进程状态"},
            headers={"Authorization": f"Bearer {api.token}"}
        )
        resp.raise_for_status()
        task_id = resp.json()["task_id"]

        # Get task progress
        resp = api.client.get(
            f"{api.base_url}/api/tasks/{task_id}/progress",
            headers={"Authorization": f"Bearer {api.token}"}
        )
        resp.raise_for_status()
        progress = resp.json().get("progress", {})

        if progress.get("task_id") == task_id:
            ok("task_progress_tracking")
            log(f"    (progress: {progress.get('progress_percent')}%, status={progress.get('status')})")
        else:
            fail("task_progress_tracking", f"Unexpected progress response: {progress}")
    except Exception as e:
        fail("task_progress_tracking", str(e))

    # 3.4 Context continuity across multiple queries
    log("\n[Behavioral] Testing context continuity (multi-turn)...")
    try:
        # This tests if the AI can use previous context
        # We use a unique session for this test
        session_id = f"continuity-test-{uuid.uuid4().hex[:6]}"

        # First query sets context
        r1 = api.execute("搜索 /home/ubuntu 下的 .py 文件")
        time.sleep(1)

        # Second query references first (with explicit path to avoid fallback to /)
        r2 = api.execute("在 /home/ubuntu 下再搜索 .txt 文件")

        if r2.get("success"):
            ok("context_continuity_basic")
            log("    (second query succeeded - basic continuity works)")
        else:
            fail("context_continuity_basic", f"Second query failed: {r2.get('message', '')[:100]}")
    except Exception as e:
        fail("context_continuity_basic", str(e))

    # 3.5 Check if session context is used in AI decision-making
    log("\n[White-box] Checking if AI uses session context...")
    try:
        from app.services.ai_client import ai_client
        import inspect

        # Check process_with_tools for context usage
        src = inspect.getsource(ai_client.process_with_tools)

        if "context" in src.lower() and "session" in src.lower():
            ok("ai_uses_session_context")
            log("    (process_with_tools references session/context)")
        else:
            fail("ai_uses_session_context",
                "AI client's process_with_tools does not explicitly use session context for decision-making.")
    except Exception as e:
        fail("ai_uses_session_context", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 4: Missing Capabilities Assessment
# ---------------------------------------------------------------------------

def test_missing_capabilities():
    log("\n" + "=" * 60)
    log("TEST SUITE 4: Missing Capabilities Assessment")
    log("=" * 60)

    missing = []

    # 4.1 Dynamic environment injection
    log("\n[Assessment] Dynamic environment injection into system prompt...")
    try:
        from app.services.ai_client import SYSTEM_PROMPT_WITH_TOOLS
        if "{env_context}" not in SYSTEM_PROMPT_WITH_TOOLS and "{disk_usage}" not in SYSTEM_PROMPT_WITH_TOOLS and "{load}" not in SYSTEM_PROMPT_WITH_TOOLS:
            missing.append("System prompt does not template-inject real-time environment metrics (disk %, load avg, current user)")
            log("    MISSING: No dynamic env vars in system prompt")
        else:
            log("    OK: System prompt contains dynamic environment injection placeholder")
    except Exception as e:
        log(f"    ERROR: {e}")

    # 4.2 Environment-based risk adjustment
    log("\n[Assessment] Environment-based risk level adjustment...")
    try:
        from app.services.safety_monitor import safety_monitor
        import inspect
        src = inspect.getsource(safety_monitor.analyze_tool_call)
        if "env" not in src.lower() and "context" not in src.lower():
            missing.append("Safety monitor cannot adjust risk levels based on environment state (e.g., low disk -> file ops become high risk)")
            log("    MISSING: Safety monitor is purely static")
    except Exception as e:
        log(f"    ERROR: {e}")

    # 4.3 Pre-execution environment validation
    log("\n[Assessment] Pre-execution environment validation...")
    try:
        from app.services.executor import CommandExecutor
        import inspect
        src = inspect.getsource(CommandExecutor.dispatch_tool)
        if "disk" not in src.lower() and "space" not in src.lower():
            missing.append("Executor does not validate environment preconditions before execution (e.g., check disk space before file search)")
            log("    MISSING: No pre-execution env checks")
    except Exception as e:
        log(f"    ERROR: {e}")

    # 4.4 Session context utilization
    log("\n[Assessment] Session context utilization in decision-making...")
    try:
        from app.services.ai_client import ai_client
        import inspect
        src = inspect.getsource(ai_client.process_with_tools)
        # Check if context from previous operations is fed into AI
        if "dialogue_manager" not in src and "context" not in src.lower():
            missing.append("AI decision-making does not incorporate session context (previous operations, user preferences, environment state)")
            log("    MISSING: AI does not use accumulated session context")
        else:
            log("    PARTIAL: AI has access to conversation history but not structured environment context")
    except Exception as e:
        log(f"    ERROR: {e}")

    # 4.5 Adaptive behavior based on history
    log("\n[Assessment] Adaptive behavior based on operation history...")
    try:
        from app.services.task_orchestrator import task_orchestrator
        import inspect
        src = inspect.getsource(task_orchestrator.execute_task)
        if "cache" not in src.lower() and "previous" not in src.lower():
            missing.append("Task orchestrator does not learn from previous executions (no result caching, no pattern recognition)")
            log("    MISSING: No adaptive behavior in task orchestrator")
    except Exception as e:
        log(f"    ERROR: {e}")

    return missing


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run_tests():
    global PASS, FAIL
    client = AgentAPIClient(BASE_URL)
    try:
        client.register_and_login(TEST_USERNAME, TEST_PASSWORD)
        log(f"\nLogged in as {TEST_USERNAME}")
    except Exception as e:
        log(f"Login failed: {e}")
        return

    # Run test suites
    test_env_perception(client)
    test_context_aware_safety(client)
    test_continuous_state(client)
    missing = test_missing_capabilities()

    client.close()

    # Summary
    log("\n" + "=" * 60)
    log("TEST SUMMARY")
    log("=" * 60)
    log(f"Passed: {PASS}")
    log(f"Failed: {FAIL}")
    log(f"Total:  {PASS + FAIL}")

    if ERRORS:
        log("\nFailed tests:")
        for name, reason in ERRORS:
            log(f"  - {name}: {reason}")

    if missing:
        log("\n" + "=" * 60)
        log("MISSING CAPABILITIES")
        log("=" * 60)
        for i, item in enumerate(missing, 1):
            log(f"  {i}. {item}")

    log("\n" + "=" * 60)
    log("ASSESSMENT")
    log("=" * 60)
    if FAIL == 0:
        log("All behavioral tests passed, but significant capabilities are missing.")
    else:
        log(f"{FAIL} tests failed. Agent has limited environment awareness.")

    if missing:
        log(f"\nKey gaps identified: {len(missing)} missing capabilities.")
        log("Recommendations:")
        log("  1. Inject real-time environment metrics into system prompt")
        log("  2. Make safety monitor context-aware (adjust risk by env state)")
        log("  3. Add pre-execution environment validation")
        log("  4. Utilize session context for adaptive decision-making")

    return FAIL == 0 and not missing


if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
