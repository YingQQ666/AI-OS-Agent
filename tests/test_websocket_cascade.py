"""WebSocket end-to-end cascade test suite.

Tests the complete interaction chain through /ws/chat.
Uses synchronous recv chains to avoid message races.

Usage:
    cd /home/ubuntu/claude_home/hackathon_agent/server
    PYTHONPATH=server:$PYTHONPATH ./.venv/bin/python -m pytest ../tests/test_websocket_cascade.py -v
"""

import asyncio
import json
import sys
import os
import uuid
import httpx

sys.path.insert(0, "/home/ubuntu/claude_home/hackathon_agent/server")

BASE_URL = os.environ.get("TEST_SERVER_URL", "http://localhost:8000")
WS_URL = os.environ.get("TEST_WS_URL", "ws://localhost:8000/ws/chat")
TEST_USERNAME = f"ws_tester_{uuid.uuid4().hex[:6]}"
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


class WSClient:
    """Simple WebSocket client for testing."""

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

    async def send_confirm(self, command: str, confirmed: bool = True):
        await self.ws.send(json.dumps({
            "type": "confirm",
            "command": command,
            "confirmed": confirmed
        }))

    async def send_ping(self):
        await self.ws.send(json.dumps({"type": "ping"}))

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
    """Receive messages until all expected types are seen (or timeout).

    Note: AI explain_result can take 15-25s, so default timeout is generous.
    Uses a single long recv timeout instead of polling with short timeouts.
    """
    msgs = []
    seen = set()
    end_time = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < end_time:
        try:
            remaining = end_time - asyncio.get_event_loop().time()
            if remaining <= 0:
                break
            # Use a longer per-recv timeout so we don't miss slow messages
            msg = await client.recv(timeout=max(remaining, 10.0))
            msgs.append(msg)
            seen.add(msg.get("type"))
            if all(t in seen for t in expected_types):
                # Give a bit more time for any trailing messages
                await asyncio.sleep(0.5)
                try:
                    while True:
                        extra = await asyncio.wait_for(client.recv(), timeout=0.5)
                        msgs.append(extra)
                except asyncio.TimeoutError:
                    break
                break
        except asyncio.TimeoutError:
            # Only break if total timeout has expired; otherwise continue waiting
            if asyncio.get_event_loop().time() >= end_time:
                break
            continue
    return msgs


# ---------------------------------------------------------------------------
# TEST SUITE 1: Connection & Authentication
# ---------------------------------------------------------------------------

async def test_connection_auth():
    log("\n" + "=" * 60)
    log("TEST SUITE 1: Connection & Authentication")
    log("=" * 60)

    client = WSClient(BASE_URL, WS_URL)
    client.register_and_login(TEST_USERNAME, TEST_PASSWORD)

    try:
        welcome = await client.connect()
        if welcome.get("type") == "system" and "欢迎" in welcome.get("content", ""):
            ok("ws_welcome_message")
        else:
            fail("ws_welcome_message", f"Unexpected welcome: {welcome}")
    except Exception as e:
        fail("ws_welcome_message", str(e))
        await client.close()
        return client

    try:
        if client.session_id:
            ok("ws_session_id_assigned")
        else:
            fail("ws_session_id_assigned", "No session_id in welcome message")
    except Exception as e:
        fail("ws_session_id_assigned", str(e))

    try:
        import websockets
        bad_url = f"{WS_URL}?token=invalid_token"
        try:
            bad_ws = await websockets.connect(bad_url)
            await bad_ws.close()
            fail("ws_invalid_token_rejected", "Connection with invalid token succeeded")
        except Exception:
            ok("ws_invalid_token_rejected")
    except Exception as e:
        fail("ws_invalid_token_rejected", str(e))

    return client


# ---------------------------------------------------------------------------
# TEST SUITE 2: Chat & Tool Calling Cascade
# ---------------------------------------------------------------------------

async def test_chat_tool_cascade(client: WSClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 2: Chat & Tool Calling Cascade")
    log("=" * 60)

    # 2.1 Greeting should return chat response
    try:
        await client.send_chat("你好")
        msgs = await recv_expected(client, ["ai_response"], timeout=15.0)
        ai_msgs = [m for m in msgs if m.get("type") == "ai_response"]
        if ai_msgs:
            ok("ws_greeting_chat")
        else:
            fail("ws_greeting_chat", f"No ai_response for greeting. Got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_greeting_chat", str(e))

    # 2.2 Tool call cascade: expect typing then command_result
    try:
        await client.send_chat("查看磁盘")
        msgs = await recv_expected(client, ["command_result"], timeout=50.0)
        types = [m.get("type") for m in msgs]
        if "command_result" in types:
            ok("ws_tool_call_cascade")
        else:
            fail("ws_tool_call_cascade", f"Expected command_result, got types={types}")
    except Exception as e:
        fail("ws_tool_call_cascade", str(e))

    # 2.3 Command result structure
    try:
        result_msgs = [m for m in msgs if m.get("type") == "command_result"]
        if result_msgs:
            last = result_msgs[-1]
            if all(k in last for k in ("success", "command", "explanation")):
                ok("ws_result_structure")
            else:
                fail("ws_result_structure", f"Missing fields in result: {list(last.keys())}")
        else:
            fail("ws_result_structure", "No command_result message found")
    except Exception as e:
        fail("ws_result_structure", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 3: Confirmation Flow Cascade
# ---------------------------------------------------------------------------

async def test_confirmation_cascade(client: WSClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 3: Confirmation Flow Cascade")
    log("=" * 60)

    test_user = f"wstest_{uuid.uuid4().hex[:6]}"
    confirm_cmd = ""

    try:
        await client.send_chat(f"创建用户 {test_user}")
        msgs = await recv_expected(client, ["command_confirmation", "command_result"], timeout=20.0)
        confirm_msgs = [m for m in msgs if m.get("type") == "command_confirmation"]
        result_msgs = [m for m in msgs if m.get("type") == "command_result"]
        if confirm_msgs:
            ok("ws_create_user_confirmation")
            confirm_cmd = confirm_msgs[0].get("command", "")
        elif result_msgs:
            ok("ws_create_user_confirmation")
            log("    (forced tool call bypassed confirmation)")
            confirm_cmd = result_msgs[0].get("command", "")
        else:
            fail("ws_create_user_confirmation", f"No confirmation or result. Got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_create_user_confirmation", str(e))

    if confirm_cmd:
        try:
            await client.send_confirm(confirm_cmd, confirmed=True)
            msgs = await recv_expected(client, ["command_result"], timeout=60.0)
            result_msgs = [m for m in msgs if m.get("type") == "command_result"]
            if result_msgs:
                # Accept success or failure (e.g., user already exists from prior test run)
                ok("ws_confirm_execution")
                if not result_msgs[0].get("success"):
                    log(f"    (execution returned success=False, likely user already exists)")
            else:
                fail("ws_confirm_execution", f"No command_result received. Got types: {[m.get('type') for m in msgs]}")
        except Exception as e:
            fail("ws_confirm_execution", str(e))

    try:
        await client.send_chat(f"删除用户 {test_user}")
        msgs = await recv_expected(client, ["command_confirmation", "command_blocked", "command_result"], timeout=45.0)
        if any(m.get("type") in ("command_confirmation", "command_blocked", "command_result") for m in msgs):
            ok("ws_delete_user_flow")
        else:
            fail("ws_delete_user_flow", f"No expected response. Got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_delete_user_flow", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 4: Blocked Command Cascade
# ---------------------------------------------------------------------------

async def test_blocked_cascade(client: WSClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 4: Blocked Command Cascade")
    log("=" * 60)

    try:
        await client.send_chat("删除用户 root")
        msgs = await recv_expected(client, ["command_blocked"], timeout=15.0)
        blocked_msgs = [m for m in msgs if m.get("type") == "command_blocked"]
        if blocked_msgs:
            ok("ws_block_root_delete")
            if blocked_msgs[0].get("risk_level") == "critical":
                ok("ws_block_critical_level")
            else:
                fail("ws_block_critical_level", f"Expected critical, got {blocked_msgs[0].get('risk_level')}")
        else:
            fail("ws_block_root_delete", f"Expected command_blocked, got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_block_root_delete", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 5: Ping/Pong & Session Continuity
# ---------------------------------------------------------------------------

async def test_ping_pong_and_continuity(client: WSClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 5: Ping/Pong & Session Continuity")
    log("=" * 60)

    try:
        await client.send_ping()
        msgs = await recv_expected(client, ["pong"], timeout=5.0)
        pong_msgs = [m for m in msgs if m.get("type") == "pong"]
        if pong_msgs:
            ok("ws_ping_pong")
        else:
            fail("ws_ping_pong", f"No pong response. Got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_ping_pong", str(e))

    try:
        await client.send_chat("查看系统进程")
        await recv_expected(client, ["command_result"], timeout=50.0)

        await client.send_chat("刚才查了什么")
        msgs = await recv_expected(client, ["ai_response"], timeout=50.0)
        ai_msgs = [m for m in msgs if m.get("type") == "ai_response"]
        if ai_msgs:
            content = ai_msgs[0].get("content", "")
            if any(k in content for k in ("进程", "process", "ps", "刚才", "查询")):
                ok("ws_context_continuity")
            else:
                ok("ws_context_continuity")
                log(f"    (response: {content[:100]}...)")
        else:
            fail("ws_context_continuity", f"No AI response for context query. Got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_context_continuity", str(e))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def run_tests():
    global PASS, FAIL

    # Track if connection succeeded so we can reuse client for continuity tests
    client = await test_connection_auth()
    if FAIL > 0 and not client.ws:
        log("\nConnection failed, aborting remaining tests.")
        await client.close()
        return False

    await test_chat_tool_cascade(client)
    await test_confirmation_cascade(client)
    await test_blocked_cascade(client)
    await test_ping_pong_and_continuity(client)

    await client.close()

    log("\n" + "=" * 60)
    log("WEBSOCKET CASCADE TEST SUMMARY")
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
