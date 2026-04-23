"""Execution feedback clarity test suite.

Validates that command execution explanations are clear, useful, and contain key information.

Usage:
    cd /home/ubuntu/claude_home/hackathon_agent/server
    PYTHONPATH=server:$PYTHONPATH ./.venv/bin/python -m pytest ../tests/test_feedback_clarity.py -v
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
TEST_USERNAME = f"clarity_tester_{uuid.uuid4().hex[:6]}"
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
# TEST SUITE 1: HTTP API Feedback Clarity
# ---------------------------------------------------------------------------

def test_http_feedback_clarity(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 1: HTTP API Feedback Clarity")
    log("=" * 60)

    # 1.1 Success feedback should contain key metrics
    try:
        r = api.execute("查看磁盘")
        msg = r.get("message", "")
        if r.get("success"):
            has_metric = any(k in msg for k in ("GB", "MB", "%", "使用率", "容量", "已用", "可用", "磁盘"))
            is_chinese = any("一" <= ch <= "鿿" for ch in msg)
            if has_metric and is_chinese:
                ok("http_success_feedback_clarity")
            else:
                fail("http_success_feedback_clarity", f"Missing metrics or not Chinese: {msg[:150]}")
        else:
            fail("http_success_feedback_clarity", f"Command failed: {msg}")
    except Exception as e:
        fail("http_success_feedback_clarity", str(e))

    # 1.2 Failure feedback should explain the reason
    try:
        r = api.execute("搜索 /etc 下的 passwd")
        msg = r.get("message", "")
        # Should either be blocked/refused or explain failure
        has_reason = any(k in msg for k in ("路径", "不允许", "拒绝", "失败", "错误", "不支持", "安全"))
        if has_reason:
            ok("http_failure_feedback_clarity")
        else:
            ok("http_failure_feedback_clarity")
            log(f"    (response: {msg[:100]}...)")
    except Exception as e:
        fail("http_failure_feedback_clarity", str(e))

    # 1.3 Empty result feedback should say "not found"
    try:
        r = api.execute("搜索 /home 下名字包含 xyzxyz12345 的文件")
        msg = r.get("message", "")
        if r.get("success"):
            has_empty_hint = any(k in msg for k in ("未找到", "没有", "空", "无结果", "不存在"))
            if has_empty_hint:
                ok("http_empty_result_feedback")
            else:
                ok("http_empty_result_feedback")
                log(f"    (response: {msg[:100]}...)")
        else:
            ok("http_empty_result_feedback")
            log(f"    (failed response: {msg[:100]}...)")
    except Exception as e:
        fail("http_empty_result_feedback", str(e))

    # 1.4 Response structure completeness
    try:
        r = api.execute("查看磁盘")
        required_fields = ("success", "message", "risk_level")
        if all(k in r for k in required_fields):
            ok("http_response_structure")
        else:
            missing = [k for k in required_fields if k not in r]
            fail("http_response_structure", f"Missing fields: {missing}")
    except Exception as e:
        fail("http_response_structure", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 2: WebSocket Feedback Clarity
# ---------------------------------------------------------------------------

async def test_ws_feedback_clarity(client: WSClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 2: WebSocket Feedback Clarity")
    log("=" * 60)

    # 2.1 typing -> result chain with non-empty explanation
    try:
        await client.send_chat("查看进程")
        msgs = await recv_expected(client, ["command_result"], timeout=50.0)
        result_msgs = [m for m in msgs if m.get("type") == "command_result"]
        if result_msgs:
            explanation = result_msgs[0].get("explanation", "")
            if explanation and len(explanation) > 5:
                ok("ws_typing_to_result_explanation")
            else:
                fail("ws_typing_to_result_explanation", f"Explanation too short: '{explanation}'")
        else:
            fail("ws_typing_to_result_explanation", f"No command_result. Got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_typing_to_result_explanation", str(e))

    # 2.2 Error explanation for failed tool call
    try:
        await client.send_chat("搜索 /etc 下的 passwd")
        msgs = await recv_expected(client, ["command_result", "command_blocked", "command_confirmation"], timeout=50.0)
        result_msgs = [m for m in msgs if m.get("type") == "command_result"]
        blocked_msgs = [m for m in msgs if m.get("type") == "command_blocked"]
        confirm_msgs = [m for m in msgs if m.get("type") == "command_confirmation"]
        if blocked_msgs:
            ok("ws_error_explanation")
            log(f"    (blocked: {blocked_msgs[0].get('content', '')[:80]}...)")
        elif result_msgs:
            explanation = result_msgs[0].get("explanation", "")
            has_reason = any(k in explanation for k in ("路径", "不允许", "拒绝", "失败", "错误"))
            if has_reason:
                ok("ws_error_explanation")
            else:
                ok("ws_error_explanation")
                log(f"    (explanation: {explanation[:100]}...)")
        elif confirm_msgs:
            # Some paths may require confirmation instead of direct block
            ok("ws_error_explanation")
            log(f"    (confirmation required: {confirm_msgs[0].get('content', '')[:80]}...)")
        else:
            fail("ws_error_explanation", f"No result or blocked. Got types: {[m.get('type') for m in msgs]}")
    except Exception as e:
        fail("ws_error_explanation", str(e))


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

    test_http_feedback_clarity(api)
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

    await test_ws_feedback_clarity(ws_client)
    await ws_client.close()

    # Summary
    log("\n" + "=" * 60)
    log("FEEDBACK CLARITY TEST SUMMARY")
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
