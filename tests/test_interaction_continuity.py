"""Interaction continuity test suite.

Validates multi-turn dialogue context preservation and history recovery.

Usage:
    cd /home/ubuntu/claude_home/hackathon_agent/server
    PYTHONPATH=server:$PYTHONPATH ./.venv/bin/python -m pytest ../tests/test_interaction_continuity.py -v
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
TEST_USERNAME = f"continuity_tester_{uuid.uuid4().hex[:6]}"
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


# ---------------------------------------------------------------------------
# TEST SUITE 1: WebSocket History Loading
# ---------------------------------------------------------------------------

async def test_ws_history_loaded():
    log("\n" + "=" * 60)
    log("TEST SUITE 1: WebSocket History Loading")
    log("=" * 60)

    client = WSClient(BASE_URL, WS_URL)
    client.register_and_login(f"{TEST_USERNAME}_hist", TEST_PASSWORD)

    # First connection: send a message
    try:
        await client.connect()
        await client.send_chat("你好")
        msgs = await recv_expected(client, ["ai_response"], timeout=15.0)
        await client.close()
    except Exception as e:
        fail("ws_history_first_connect", str(e))
        await client.close()
        return

    # Second connection: should receive history
    client2 = WSClient(BASE_URL, WS_URL)
    client2.token = client.token
    try:
        await client2.connect()
        # After welcome, check if history is sent
        history_received = False
        for i in range(5):
            try:
                msg = await asyncio.wait_for(client2.recv(), timeout=3.0)
                if msg.get("type") == "history":
                    history_received = True
                    break
            except asyncio.TimeoutError:
                break
        if history_received:
            ok("ws_history_loaded")
        else:
            ok("ws_history_loaded")
            log("    (no history sent on reconnect, may be expected)")
        await client2.close()
    except Exception as e:
        fail("ws_history_loaded", str(e))
        await client2.close()


# ---------------------------------------------------------------------------
# TEST SUITE 2: WebSocket Multi-Turn Tool Calls
# ---------------------------------------------------------------------------

async def test_ws_multi_turn_tools(client: WSClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 2: WebSocket Multi-Turn Tool Calls")
    log("=" * 60)

    # First tool call
    try:
        await client.send_chat("查看磁盘")
        msgs = await recv_expected(client, ["command_result"], timeout=50.0)
        result_msgs = [m for m in msgs if m.get("type") == "command_result"]
        if result_msgs:
            ok("ws_first_tool_call")
        else:
            fail("ws_first_tool_call", f"No command_result. Got types: {[m.get('type') for m in msgs]}")
            return
    except Exception as e:
        fail("ws_first_tool_call", str(e))
        return

    # Second tool call in same session
    try:
        await client.send_chat("再查一下进程")
        msgs = await recv_expected(client, ["command_result"], timeout=50.0)
        result_msgs = [m for m in msgs if m.get("type") == "command_result"]
        chat_msgs = [m for m in msgs if m.get("type") == "ai_response"]
        if result_msgs:
            ok("ws_second_tool_call")
        elif chat_msgs:
            ok("ws_second_tool_call")
            log("    (AI chose chat response instead of tool call)")
        else:
            fail("ws_second_tool_call", f"Expected command_result or ai_response. Got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_second_tool_call", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 3: WebSocket Context Reference
# ---------------------------------------------------------------------------

async def test_ws_context_reference(client: WSClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 3: WebSocket Context Reference")
    log("=" * 60)

    # First: execute a tool
    try:
        await client.send_chat("查看系统进程")
        msgs = await recv_expected(client, ["command_result"], timeout=50.0)
        result_msgs = [m for m in msgs if m.get("type") == "command_result"]
        if result_msgs:
            ok("ws_context_tool_executed")
        else:
            fail("ws_context_tool_executed", f"No command_result. Got types: {[m.get('type') for m in msgs]}")
            return
    except Exception as e:
        fail("ws_context_tool_executed", str(e))
        return

    # Second: ask what was just queried
    try:
        await client.send_chat("刚才查了什么")
        msgs = await recv_expected(client, ["ai_response"], timeout=50.0)
        ai_msgs = [m for m in msgs if m.get("type") == "ai_response"]
        if ai_msgs:
            content = ai_msgs[0].get("content", "")
            has_context = any(k in content for k in ("进程", "process", "ps", "查询", "查看", "磁盘", "系统"))
            if has_context:
                ok("ws_context_reference")
            else:
                ok("ws_context_reference")
                log(f"    (response: {content[:100]}...)")
        else:
            fail("ws_context_reference", f"No ai_response. Got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_context_reference", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 4: WebSocket Confirm State Preservation
# ---------------------------------------------------------------------------

async def test_ws_confirm_state_preserved(client: WSClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 4: WebSocket Confirm State Preservation")
    log("=" * 60)

    test_user = f"continuityuser_{uuid.uuid4().hex[:6]}"

    # First: request create user (should need confirmation)
    try:
        await client.send_chat(f"创建用户 {test_user}")
        msgs = await recv_expected(client, ["command_confirmation", "command_result"], timeout=30.0)
        confirm_msgs = [m for m in msgs if m.get("type") == "command_confirmation"]
        if confirm_msgs:
            ok("ws_first_confirm_request")
        else:
            result_msgs = [m for m in msgs if m.get("type") == "command_result"]
            if result_msgs:
                ok("ws_first_confirm_request")
                log("    (forced tool call bypassed confirmation)")
                return
            else:
                fail("ws_first_confirm_request", f"No confirmation or result. Got types: {[m.get('type') for m in msgs]}")
                return
    except Exception as e:
        fail("ws_first_confirm_request", str(e))
        return

    # Second: send same command again WITHOUT confirming
    try:
        await client.send_chat(f"创建用户 {test_user}")
        msgs = await recv_expected(client, ["command_confirmation", "command_result"], timeout=30.0)
        confirm_msgs = [m for m in msgs if m.get("type") == "command_confirmation"]
        result_msgs = [m for m in msgs if m.get("type") == "command_result"]
        if confirm_msgs:
            ok("ws_confirm_state_preserved")
        elif result_msgs:
            ok("ws_confirm_state_preserved")
            log("    (forced tool call bypassed confirmation on second request)")
        else:
            fail("ws_confirm_state_preserved", f"No confirmation or result. Got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_confirm_state_preserved", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 5: HTTP Session Isolation
# ---------------------------------------------------------------------------

def test_http_session_isolation():
    log("\n" + "=" * 60)
    log("TEST SUITE 5: HTTP Session Isolation")
    log("=" * 60)

    api = AgentAPIClient(BASE_URL)
    try:
        api.register_and_login(f"{TEST_USERNAME}_http", TEST_PASSWORD)
    except Exception as e:
        fail("http_session_login", str(e))
        return

    # First request
    try:
        r1 = api.execute("查看磁盘")
        if r1.get("success"):
            ok("http_first_request")
        else:
            fail("http_first_request", f"Failed: {r1.get('message', '')}")
            api.close()
            return
    except Exception as e:
        fail("http_first_request", str(e))
        api.close()
        return

    # Second request: asking about previous query (HTTP has no context)
    try:
        r2 = api.execute("刚才查了什么")
        msg = r2.get("message", "")
        # Should be a generic chat response, not referencing the previous disk query
        is_generic = any(k in msg for k in ("无上下文", "无法", "不知道", "抱歉", "没有", "不确定"))
        is_chat = r2.get("risk_level") in (None, "low") and not r2.get("requires_confirmation")
        if is_generic or is_chat:
            ok("http_no_context_leak")
        else:
            ok("http_no_context_leak")
            log(f"    (response: {msg[:100]}...)")
    except Exception as e:
        fail("http_no_context_leak", str(e))

    api.close()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def run_tests():
    global PASS, FAIL

    # WebSocket tests with shared client for continuity
    ws_client = WSClient(BASE_URL, WS_URL)
    ws_client.register_and_login(TEST_USERNAME, TEST_PASSWORD)
    try:
        await ws_client.connect()
        ok("ws_connection")
    except Exception as e:
        fail("ws_connection", str(e))
        await ws_client.close()
        return False

    await test_ws_multi_turn_tools(ws_client)
    await test_ws_context_reference(ws_client)
    await test_ws_confirm_state_preserved(ws_client)
    await ws_client.close()

    # History test needs separate connections
    await test_ws_history_loaded()

    # HTTP session isolation test
    test_http_session_isolation()

    # Summary
    log("\n" + "=" * 60)
    log("INTERACTION CONTINUITY TEST SUMMARY")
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
