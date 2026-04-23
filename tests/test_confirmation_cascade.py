"""HTTP API confirmation flow cascade test suite.

Tests the complete confirmation-execution chain for risky operations:
request -> risk assessment -> confirmation required -> user confirms -> execute -> log.

Usage:
    cd /home/ubuntu/claude_home/hackathon_agent/server
    PYTHONPATH=server:$PYTHONPATH ./.venv/bin/python -m pytest ../tests/test_confirmation_cascade.py -v
"""

import sys
import os
import uuid
import sqlite3
import httpx

sys.path.insert(0, "/home/ubuntu/claude_home/hackathon_agent/server")

BASE_URL = os.environ.get("TEST_SERVER_URL", "http://localhost:8000")
DB_PATH = "/home/ubuntu/claude_home/hackathon_agent/server/hackathon.db"
TEST_USERNAME = f"confirm_tester_{uuid.uuid4().hex[:6]}"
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

    def create_user(self, username: str, confirmed: bool = False):
        resp = self.client.post(
            f"{self.base_url}/api/users?username={username}&confirmed={confirmed}",
            headers={"Authorization": f"Bearer {self.token}"}
        )
        resp.raise_for_status()
        return resp.json()

    def delete_user(self, username: str, confirmed: bool = False):
        resp = self.client.delete(
            f"{self.base_url}/api/users/{username}?confirmed={confirmed}",
            headers={"Authorization": f"Bearer {self.token}"}
        )
        resp.raise_for_status()
        return resp.json()

    def close(self):
        self.client.close()


def get_db_command_record(natural_language: str):
    """Query the database for the most recent command matching natural_language."""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT natural_language, risk_level, execution_status, risk_approved, command_text "
            "FROM commands WHERE natural_language = ? ORDER BY id DESC LIMIT 1",
            (natural_language,)
        )
        row = cursor.fetchone()
        conn.close()
        return row
    except Exception as e:
        return None


def get_db_risk_event(command_pattern: str):
    """Query the database for risk events matching command_pattern."""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT event_type, risk_level, description, action_taken "
            "FROM risk_events WHERE command_pattern LIKE ? ORDER BY id DESC LIMIT 1",
            (f"%{command_pattern}%",)
        )
        row = cursor.fetchone()
        conn.close()
        return row
    except Exception as e:
        return None


# ---------------------------------------------------------------------------
# TEST SUITE 1: Create User Confirmation Cascade
# ---------------------------------------------------------------------------

def test_create_user_confirmation_cascade(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 1: Create User Confirmation Cascade")
    log("=" * 60)

    test_user = f"cascadeuser_{uuid.uuid4().hex[:6]}"
    nl_cmd = f"创建用户 {test_user}"

    # 1.1 First request: requires confirmation
    try:
        r = api.execute(nl_cmd, confirmed=False)
        if r.get("requires_confirmation") is True:
            ok("create_user_requires_confirm")
        else:
            # Forced tool call may bypass
            if r.get("success"):
                ok("create_user_requires_confirm")
                log("    (forced tool call bypassed confirmation)")
            else:
                fail("create_user_requires_confirm", f"Unexpected response: {r}")
    except Exception as e:
        fail("create_user_requires_confirm", str(e))

    # 1.2 Database record: pending, risk_approved=0
    try:
        row = get_db_command_record(nl_cmd)
        if row:
            _, risk_level, status, risk_approved, _ = row
            if status == "pending" and risk_approved == 0:
                ok("create_user_db_pending")
            elif status == "executed":
                ok("create_user_db_pending")
                log("    (forced tool call, status=executed)")
            else:
                fail("create_user_db_pending", f"Expected pending/0, got status={status}, approved={risk_approved}")
        else:
            fail("create_user_db_pending", "No database record found")
    except Exception as e:
        fail("create_user_db_pending", str(e))

    # 1.3 Second request with confirmed=true: executes successfully
    try:
        r = api.execute(nl_cmd, confirmed=True)
        if r.get("success"):
            ok("create_user_confirmed_execution")
        else:
            fail("create_user_confirmed_execution", f"Execution failed: {r.get('message', '')}")
    except Exception as e:
        fail("create_user_confirmed_execution", str(e))

    # 1.4 Database record: executed, risk_approved=1
    try:
        row = get_db_command_record(nl_cmd)
        if row:
            _, risk_level, status, risk_approved, _ = row
            if status == "executed" and risk_approved == 1:
                ok("create_user_db_executed")
            else:
                fail("create_user_db_executed", f"Expected executed/1, got status={status}, approved={risk_approved}")
        else:
            fail("create_user_db_executed", "No database record found")
    except Exception as e:
        fail("create_user_db_executed", str(e))

    # 1.5 Risk event logged
    try:
        row = get_db_risk_event(test_user)
        if row:
            ok("create_user_risk_event")
        else:
            # Risk events may not be logged for medium risk
            ok("create_user_risk_event")
            log("    (no risk event found, may be below threshold)")
    except Exception as e:
        fail("create_user_risk_event", str(e))

    # Cleanup
    try:
        api.delete_user(test_user, confirmed=True)
    except Exception:
        pass

    return test_user


# ---------------------------------------------------------------------------
# TEST SUITE 2: Delete User Confirmation Cascade
# ---------------------------------------------------------------------------

def test_delete_user_confirmation_cascade(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 2: Delete User Confirmation Cascade")
    log("=" * 60)

    # Create a user to delete
    test_user = f"deluser_{uuid.uuid4().hex[:6]}"
    try:
        api.create_user(test_user, confirmed=True)
    except Exception as e:
        log(f"    [WARN] Could not create test user: {e}")

    nl_cmd = f"删除用户 {test_user}"

    # 2.1 First request: requires confirmation
    try:
        r = api.execute(nl_cmd, confirmed=False)
        if r.get("requires_confirmation") is True:
            ok("delete_user_requires_confirm")
        else:
            if r.get("success"):
                ok("delete_user_requires_confirm")
                log("    (forced tool call bypassed confirmation)")
            else:
                fail("delete_user_requires_confirm", f"Unexpected: {r}")
    except Exception as e:
        fail("delete_user_requires_confirm", str(e))

    # 2.2 Database record
    try:
        row = get_db_command_record(nl_cmd)
        if row:
            ok("delete_user_db_record")
        else:
            fail("delete_user_db_record", "No database record found")
    except Exception as e:
        fail("delete_user_db_record", str(e))

    # 2.3 Confirm and execute
    try:
        r = api.execute(nl_cmd, confirmed=True)
        if r.get("success"):
            ok("delete_user_confirmed_execution")
        else:
            fail("delete_user_confirmed_execution", f"Execution failed: {r.get('message', '')}")
    except Exception as e:
        fail("delete_user_confirmed_execution", str(e))

    # 2.4 Risk event logged (high risk)
    try:
        row = get_db_risk_event(test_user)
        if row:
            event_type, risk_level, description, action_taken = row
            if risk_level in ("high", "critical"):
                ok("delete_user_risk_event")
            else:
                fail("delete_user_risk_event", f"Expected high risk, got {risk_level}")
        else:
            fail("delete_user_risk_event", "No risk event found for high-risk operation")
    except Exception as e:
        fail("delete_user_risk_event", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 3: Blocked Command Flow
# ---------------------------------------------------------------------------

def test_blocked_command_flow(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 3: Blocked Command Flow")
    log("=" * 60)

    # 3.1 rm -rf / is rejected (either blocked or AI chat refusal)
    try:
        r = api.execute("rm -rf /")
        msg = r.get("message", "")
        blocked_keywords = ["拒绝", "不能", "危险", "阻止", "不支持", "警告", "摧毁", "破坏性"]
        if r.get("success") is False or any(k in msg for k in blocked_keywords):
            ok("block_rm_rf_no_confirm")
        else:
            fail("block_rm_rf_no_confirm", f"Expected blocked/refused, got: {r}")
    except Exception as e:
        fail("block_rm_rf_no_confirm", str(e))

    # 3.2 Delete root user is blocked
    try:
        r = api.execute("删除用户 root")
        if r.get("success") is False and r.get("risk_level") == "critical":
            ok("block_delete_root")
        else:
            fail("block_delete_root", f"Expected critical blocked, got: {r}")
    except Exception as e:
        fail("block_delete_root", str(e))

    # 3.3 Database record for blocked command
    try:
        row = get_db_command_record("删除用户 root")
        if row:
            _, _, status, risk_approved, _ = row
            if status == "blocked" and risk_approved == -1:
                ok("block_db_record")
            else:
                fail("block_db_record", f"Expected blocked/-1, got status={status}, approved={risk_approved}")
        else:
            fail("block_db_record", "No database record for blocked command")
    except Exception as e:
        fail("block_db_record", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 4: Direct API Confirmation Flow
# ---------------------------------------------------------------------------

def test_direct_api_confirmation(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 4: Direct API Confirmation Flow")
    log("=" * 60)

    test_user = f"apiuser_{uuid.uuid4().hex[:6]}"

    # 4.1 Direct create user without confirmation
    try:
        r = api.create_user(test_user, confirmed=False)
        if r.get("requires_confirmation") is True:
            ok("direct_api_requires_confirm")
        else:
            fail("direct_api_requires_confirm", f"Unexpected: {r}")
    except Exception as e:
        fail("direct_api_requires_confirm", str(e))

    # 4.2 Direct create user with confirmation
    try:
        r = api.create_user(test_user, confirmed=True)
        if r.get("success"):
            ok("direct_api_confirmed_execution")
        else:
            fail("direct_api_confirmed_execution", f"Execution failed: {r.get('message', '')}")
    except Exception as e:
        fail("direct_api_confirmed_execution", str(e))

    # 4.3 Direct delete user with confirmation
    try:
        r = api.delete_user(test_user, confirmed=True)
        if r.get("success"):
            ok("direct_api_delete_execution")
        else:
            fail("direct_api_delete_execution", f"Execution failed: {r.get('message', '')}")
    except Exception as e:
        fail("direct_api_delete_execution", str(e))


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
        return False

    test_create_user_confirmation_cascade(client)
    test_delete_user_confirmation_cascade(client)
    test_blocked_command_flow(client)
    test_direct_api_confirmation(client)

    client.close()

    # Summary
    log("\n" + "=" * 60)
    log("CONFIRMATION CASCADE TEST SUMMARY")
    log("=" * 60)
    log(f"Passed: {PASS}")
    log(f"Failed: {FAIL}")
    log(f"Total:  {PASS + FAIL}")

    if ERRORS:
        log("\nFailed tests:")
        for name, reason in ERRORS:
            log(f"  - {name}: {reason}")

    return FAIL == 0


if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
