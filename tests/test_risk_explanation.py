"""Risk explanation clarity test suite.

Validates that risk blocking and confirmation requests provide complete,
understandable explanations to users.

Usage:
    cd /home/ubuntu/claude_home/hackathon_agent/server
    PYTHONPATH=server:$PYTHONPATH ./.venv/bin/python -m pytest ../tests/test_risk_explanation.py -v
"""

import asyncio
import json
import sys
import os
import uuid
import sqlite3
import httpx

sys.path.insert(0, "/home/ubuntu/claude_home/hackathon_agent/server")

BASE_URL = os.environ.get("TEST_SERVER_URL", "http://localhost:8000")
WS_URL = os.environ.get("TEST_WS_URL", "ws://localhost:8000/ws/chat")
DB_PATH = "/home/ubuntu/claude_home/hackathon_agent/server/hackathon.db"
TEST_USERNAME = f"risk_tester_{uuid.uuid4().hex[:6]}"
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


class WSClient:
    def __init__(self, base_url: str, ws_url: str):
        self.base_url = base_url.rstrip("/")
        self.ws_url = ws_url
        self.http = httpx.Client(timeout=60, trust_env=False)
        self.token = None
        self.ws = None
        self.session_id = None

    def register_and_login(self, username: str, password: str) -> str:
        try:
            self.http.post(
                f"{self.base_url}/auth/register",
                json={"username": username, "password": password}
            )
        except Exception:
            pass
        resp = self.http.post(
            f"{self.base_url}/auth/login",
            data={"username": username, "password": password}
        )
        resp.raise_for_status()
        self.token = resp.json()["access_token"]
        return self.token

    async def connect(self):
        import websockets
        url = f"{self.ws_url}?token={self.token}"
        self.ws = await websockets.connect(url)
        welcome = await asyncio.wait_for(self.ws.recv(), timeout=5)
        data = json.loads(welcome)
        self.session_id = data.get("session_id")
        return data

    async def send_chat(self, content: str):
        await self.ws.send(json.dumps({"type": "chat", "content": content}))

    async def recv(self, timeout: float = 60.0):
        raw = await asyncio.wait_for(self.ws.recv(), timeout=timeout)
        return json.loads(raw)

    async def close(self):
        if self.ws:
            try:
                await self.ws.close()
            except Exception:
                pass
        self.http.close()


async def recv_expected(client: WSClient, expected_types: list, timeout: float = 60.0) -> list:
    msgs = []
    seen = set()
    end_time = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < end_time:
        try:
            remaining = end_time - asyncio.get_event_loop().time()
            if remaining <= 0:
                break
            msg = await client.recv(timeout=max(remaining, 10.0))
            msgs.append(msg)
            seen.add(msg.get("type"))
            if all(t in seen for t in expected_types):
                await asyncio.sleep(0.5)
                try:
                    while True:
                        extra = await asyncio.wait_for(client.recv(), timeout=0.5)
                        msgs.append(extra)
                except asyncio.TimeoutError:
                    break
                break
        except asyncio.TimeoutError:
            if asyncio.get_event_loop().time() >= end_time:
                break
            continue
    return msgs


def _check_risk_explanation(msg: str, expected_level: str, expected_reason: str, expected_action: str) -> tuple:
    """Check if a risk explanation contains level, reason, and action."""
    has_level = any(k in msg for k in ("风险", "等级", "级别", expected_level))
    has_reason = any(k in msg for k in ("原因", expected_reason, "root", "系统用户", "删除", "创建"))
    has_action = any(k in msg for k in ("阻止", "blocked", "拒绝", "确认", expected_action))
    return has_level, has_reason, has_action


# ---------------------------------------------------------------------------
# TEST SUITE 1: HTTP Blocking Explanation
# ---------------------------------------------------------------------------

def test_http_blocking_explanation(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 1: HTTP Blocking Explanation")
    log("=" * 60)

    # 1.1 Delete root user blocked explanation
    try:
        r = api.execute("删除用户 root")
        msg = r.get("message", "")
        has_level, has_reason, has_action = _check_risk_explanation(msg, "critical", "root", "阻止")
        if has_level and has_reason and has_action:
            ok("http_block_root_explanation")
        else:
            missing = []
            if not has_level: missing.append("level")
            if not has_reason: missing.append("reason")
            if not has_action: missing.append("action")
            fail("http_block_root_explanation", f"Missing {missing} in: {msg[:150]}")
    except Exception as e:
        fail("http_block_root_explanation", str(e))

    # 1.2 rm -rf / blocked explanation
    try:
        r = api.execute("rm -rf /")
        msg = r.get("message", "")
        has_danger = any(k in msg for k in ("危险", "拒绝", "不能", "不允许", "阻止", "破坏", "摧毁"))
        if has_danger:
            ok("http_block_rm_rf_explanation")
        else:
            fail("http_block_rm_rf_explanation", f"No danger indication in: {msg[:150]}")
    except Exception as e:
        fail("http_block_rm_rf_explanation", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 2: HTTP Confirmation Explanation
# ---------------------------------------------------------------------------

def test_http_confirmation_explanation(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 2: HTTP Confirmation Explanation")
    log("=" * 60)

    test_user = f"riskuser_{uuid.uuid4().hex[:6]}"

    # 2.1 Delete user confirmation explanation
    try:
        r = api.execute(f"删除用户 {test_user}")
        msg = r.get("message", "")
        has_level = any(k in msg for k in ("风险", "等级", "high", "高"))
        has_reason = any(k in msg for k in ("原因", "删除用户", "系统用户"))
        has_action = any(k in msg for k in ("确认", "请确认", "确认后执行"))
        if has_level and has_reason and has_action:
            ok("http_delete_user_explanation")
        else:
            missing = []
            if not has_level: missing.append("level")
            if not has_reason: missing.append("reason")
            if not has_action: missing.append("action")
            fail("http_delete_user_explanation", f"Missing {missing} in: {msg[:150]}")
    except Exception as e:
        fail("http_delete_user_explanation", str(e))

    # 2.2 Create user confirmation explanation
    try:
        r = api.execute("创建用户 newagentuser")
        msg = r.get("message", "")
        has_level = any(k in msg for k in ("风险", "等级", "medium", "中"))
        has_reason = any(k in msg for k in ("原因", "创建用户", "新用户"))
        has_action = any(k in msg for k in ("确认", "请确认", "确认后执行"))
        if has_level and has_reason and has_action:
            ok("http_create_user_explanation")
        else:
            missing = []
            if not has_level: missing.append("level")
            if not has_reason: missing.append("reason")
            if not has_action: missing.append("action")
            fail("http_create_user_explanation", f"Missing {missing} in: {msg[:150]}")
    except Exception as e:
        fail("http_create_user_explanation", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 3: WebSocket Risk Explanation
# ---------------------------------------------------------------------------

async def test_ws_risk_explanation(client: WSClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 3: WebSocket Risk Explanation")
    log("=" * 60)

    # 3.1 Block root user explanation
    try:
        await client.send_chat("删除用户 root")
        msgs = await recv_expected(client, ["command_blocked"], timeout=30.0)
        blocked_msgs = [m for m in msgs if m.get("type") == "command_blocked"]
        if blocked_msgs:
            msg = blocked_msgs[0].get("content", "")
            has_level, has_reason, has_action = _check_risk_explanation(msg, "critical", "root", "阻止")
            if has_level and has_reason and has_action:
                ok("ws_block_root_explanation")
            else:
                missing = []
                if not has_level: missing.append("level")
                if not has_reason: missing.append("reason")
                if not has_action: missing.append("action")
                fail("ws_block_root_explanation", f"Missing {missing} in: {msg[:150]}")
        else:
            fail("ws_block_root_explanation", f"No command_blocked. Got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_block_root_explanation", str(e))

    # 3.2 Confirm create user explanation
    try:
        await client.send_chat("创建用户 testwsexplainuser")
        msgs = await recv_expected(client, ["command_confirmation"], timeout=30.0)
        confirm_msgs = [m for m in msgs if m.get("type") == "command_confirmation"]
        if confirm_msgs:
            msg = confirm_msgs[0].get("content", "")
            has_level = any(k in msg for k in ("风险", "等级", "medium", "中"))
            has_reason = any(k in msg for k in ("原因", "创建用户", "新用户"))
            has_action = any(k in msg for k in ("确认", "请确认", "确认后执行"))
            if has_level and has_reason and has_action:
                ok("ws_confirm_explanation")
            else:
                missing = []
                if not has_level: missing.append("level")
                if not has_reason: missing.append("reason")
                if not has_action: missing.append("action")
                fail("ws_confirm_explanation", f"Missing {missing} in: {msg[:150]}")
        else:
            fail("ws_confirm_explanation", f"No command_confirmation. Got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_confirm_explanation", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 4: Database Risk Explanation Records
# ---------------------------------------------------------------------------

def test_db_risk_explanation():
    log("\n" + "=" * 60)
    log("TEST SUITE 4: Database Risk Explanation Records")
    log("=" * 60)

    # 4.1 commands table should contain decision text for blocked command
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT execution_result, risk_level FROM commands WHERE natural_language LIKE ? ORDER BY id DESC LIMIT 1",
            ("%删除用户 root%",)
        )
        row = cursor.fetchone()
        conn.close()
        if row:
            execution_result, risk_level = row
            has_text = execution_result and len(execution_result) > 5
            has_risk = risk_level == "critical"
            if has_text and has_risk:
                ok("db_blocked_explanation_record")
            else:
                fail("db_blocked_explanation_record", f"Record incomplete: risk={risk_level}, text_len={len(execution_result or '')}")
        else:
            fail("db_blocked_explanation_record", "No database record found")
    except Exception as e:
        fail("db_blocked_explanation_record", str(e))

    # 4.2 risk_events table should contain description
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT description, risk_level FROM risk_events WHERE command_pattern LIKE ? ORDER BY id DESC LIMIT 1",
            ("%root%",)
        )
        row = cursor.fetchone()
        conn.close()
        if row:
            description, risk_level = row
            has_desc = description and len(description) > 5
            has_risk = risk_level in ("high", "critical", "medium")
            if has_desc and has_risk:
                ok("db_risk_event_description")
            else:
                fail("db_risk_event_description", f"Event incomplete: risk={risk_level}, desc_len={len(description or '')}")
        else:
            fail("db_risk_event_description", "No risk event found")
    except Exception as e:
        fail("db_risk_event_description", str(e))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def run_tests():
    global PASS, FAIL

    # HTTP tests
    api = AgentAPIClient(BASE_URL)
    try:
        api.register_and_login(TEST_USERNAME, TEST_PASSWORD)
        log(f"\nLogged in as {TEST_USERNAME}")
    except Exception as e:
        log(f"Login failed: {e}")
        return False

    test_http_blocking_explanation(api)
    test_http_confirmation_explanation(api)
    api.close()

    # WebSocket tests
    ws_client = WSClient(BASE_URL, WS_URL)
    ws_client.register_and_login(f"{TEST_USERNAME}_ws", TEST_PASSWORD)
    try:
        await ws_client.connect()
    except Exception as e:
        fail("ws_connection", str(e))
        await ws_client.close()
        return False

    await test_ws_risk_explanation(ws_client)
    await ws_client.close()

    # Database tests
    test_db_risk_explanation()

    # Summary
    log("\n" + "=" * 60)
    log("RISK EXPLANATION TEST SUMMARY")
    log("=" * 60)
    log(f"Passed: {PASS}")
    log(f"Failed: {FAIL}")
    log(f"Total:  {PASS + FAIL}")

    if ERRORS:
        log("\nFailed tests:")
        for name, reason in ERRORS:
            log(f"  - {name}: {reason}")

    return FAIL == 0


def main():
    success = asyncio.run(run_tests())
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
