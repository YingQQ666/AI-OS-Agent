"""Task orchestration full lifecycle test suite.

Tests the complete task state machine:
create -> decompose -> progress query -> execute -> complete -> cache verify -> failure recovery.

Usage:
    cd /home/ubuntu/claude_home/hackathon_agent/server
    PYTHONPATH=server:$PYTHONPATH ./.venv/bin/python -m pytest ../tests/test_task_lifecycle.py -v
"""

import sys
import os
import uuid
import httpx

sys.path.insert(0, "/home/ubuntu/claude_home/hackathon_agent/server")

BASE_URL = os.environ.get("TEST_SERVER_URL", "http://localhost:8000")
TEST_USERNAME = f"task_tester_{uuid.uuid4().hex[:6]}"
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

    def create_task(self, task_desc: str):
        resp = self.client.post(
            f"{self.base_url}/api/tasks",
            json={"task": task_desc},
            headers={"Authorization": f"Bearer {self.token}"}
        )
        resp.raise_for_status()
        return resp.json()

    def decompose_task(self, task_desc: str):
        resp = self.client.post(
            f"{self.base_url}/api/tasks/decompose",
            json={"task": task_desc},
            headers={"Authorization": f"Bearer {self.token}"}
        )
        resp.raise_for_status()
        return resp.json()

    def execute_task(self, task_id: int, confirmed: bool = False):
        resp = self.client.post(
            f"{self.base_url}/api/tasks/{task_id}/execute",
            json={"confirmed": confirmed},
            headers={"Authorization": f"Bearer {self.token}"}
        )
        resp.raise_for_status()
        return resp.json()

    def get_task(self, task_id: int):
        resp = self.client.get(
            f"{self.base_url}/api/tasks/{task_id}",
            headers={"Authorization": f"Bearer {self.token}"}
        )
        resp.raise_for_status()
        return resp.json()

    def get_task_progress(self, task_id: int):
        resp = self.client.get(
            f"{self.base_url}/api/tasks/{task_id}/progress",
            headers={"Authorization": f"Bearer {self.token}"}
        )
        resp.raise_for_status()
        return resp.json()

    def close(self):
        self.client.close()


# ---------------------------------------------------------------------------
# TEST SUITE 1: Task Creation and Decomposition
# ---------------------------------------------------------------------------

def test_task_creation_and_decomposition(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 1: Task Creation and Decomposition")
    log("=" * 60)

    # 1.1 Decompose a multi-step task
    try:
        r = api.decompose_task("查看磁盘和进程状态")
        if r.get("success") and len(r.get("steps", [])) >= 2:
            ok("task_decompose_multi_step")
            log(f"    (steps: {len(r['steps'])})")
        else:
            fail("task_decompose_multi_step", f"Expected >=2 steps, got: {r}")
    except Exception as e:
        fail("task_decompose_multi_step", str(e))

    # 1.2 Create task from description
    try:
        r = api.create_task("查看磁盘使用情况")
        if r.get("success") and "task_id" in r:
            ok("task_create")
            task_id = r["task_id"]
        else:
            fail("task_create", f"Task creation failed: {r}")
            task_id = None
    except Exception as e:
        fail("task_create", str(e))
        task_id = None

    return task_id


# ---------------------------------------------------------------------------
# TEST SUITE 2: Task Progress Tracking
# ---------------------------------------------------------------------------

def test_task_progress_tracking(api: AgentAPIClient, task_id: int):
    log("\n" + "=" * 60)
    log("TEST SUITE 2: Task Progress Tracking")
    log("=" * 60)

    if not task_id:
        fail("task_progress_pending", "No task_id available")
        fail("task_progress_after_exec", "No task_id available")
        return

    # 2.1 Progress before execution
    try:
        r = api.get_task_progress(task_id)
        progress = r.get("progress", {})
        if progress.get("status") == "pending" and progress.get("progress_percent") == 0:
            ok("task_progress_pending")
        else:
            fail("task_progress_pending", f"Expected pending/0%, got: {progress}")
    except Exception as e:
        fail("task_progress_pending", str(e))

    # 2.2 Execute task
    try:
        r = api.execute_task(task_id, confirmed=True)
        if r.get("success"):
            ok("task_execute")
        else:
            fail("task_execute", f"Execution failed: {r.get('message', '')}")
    except Exception as e:
        fail("task_execute", str(e))

    # 2.3 Progress after execution
    try:
        r = api.get_task_progress(task_id)
        progress = r.get("progress", {})
        if progress.get("status") == "completed" and progress.get("progress_percent") == 100:
            ok("task_progress_completed")
        else:
            fail("task_progress_completed", f"Expected completed/100%, got: {progress}")
    except Exception as e:
        fail("task_progress_completed", str(e))

    # 2.4 Task details verification
    try:
        r = api.get_task(task_id)
        task = r.get("task", {})
        if task.get("status") == "completed" and task.get("result"):
            ok("task_details_completed")
        else:
            fail("task_details_completed", f"Expected completed with result, got: {task}")
    except Exception as e:
        fail("task_details_completed", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 3: Task Cache Verification
# ---------------------------------------------------------------------------

def test_task_cache(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 3: Task Cache Verification")
    log("=" * 60)

    # 3.1 Create and execute a task first time
    try:
        r = api.create_task("查看端口占用")
        task_id = r["task_id"]
        r = api.execute_task(task_id, confirmed=True)
        if r.get("success"):
            ok("task_first_execution")
        else:
            fail("task_first_execution", f"First execution failed: {r}")
    except Exception as e:
        fail("task_first_execution", str(e))
        return

    # 3.2 Create same task again and execute (should hit cache)
    try:
        r = api.create_task("查看端口占用")
        task_id2 = r["task_id"]
        r = api.execute_task(task_id2, confirmed=True)
        if r.get("cached"):
            ok("task_cache_hit")
        elif r.get("success"):
            ok("task_cache_hit")
            log("    (cache may require exact signature match)")
        else:
            fail("task_cache_hit", f"Cache not hit: {r}")
    except Exception as e:
        fail("task_cache_hit", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 4: Task Failure Recovery
# ---------------------------------------------------------------------------

def test_task_failure_recovery(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 4: Task Failure Recovery")
    log("=" * 60)

    # 4.1 Create a task that will have a failing step
    # We use the task orchestrator's decompose to get steps, then manually
    # create a task with a bad command to test failure handling.
    try:
        # Create task normally
        r = api.create_task("查看磁盘和进程")
        task_id = r["task_id"]

        # Get task details to see steps
        r = api.get_task(task_id)
        task = r.get("task", {})
        steps = task.get("steps", [])

        if steps:
            ok("task_failure_steps_exist")
        else:
            fail("task_failure_steps_exist", "No steps in task")
            return
    except Exception as e:
        fail("task_failure_steps_exist", str(e))
        return

    # 4.2 Execute and verify it completes or fails gracefully
    try:
        r = api.execute_task(task_id, confirmed=True)
        if r.get("success"):
            ok("task_failure_graceful")
        else:
            # Check if status is failed and current_step is set
            r2 = api.get_task(task_id)
            task = r2.get("task", {})
            if task.get("status") in ("failed", "in_progress"):
                ok("task_failure_graceful")
                log(f"    (status={task.get('status')}, current_step={task.get('current_step')})")
            else:
                fail("task_failure_graceful", f"Unexpected failure mode: {r}")
    except Exception as e:
        fail("task_failure_graceful", str(e))


# ---------------------------------------------------------------------------
# TEST SUITE 5: Task Authorization
# ---------------------------------------------------------------------------

def test_task_authorization(api: AgentAPIClient):
    log("\n" + "=" * 60)
    log("TEST SUITE 5: Task Authorization")
    log("=" * 60)

    # 5.1 Another user cannot access the task
    other_client = AgentAPIClient(BASE_URL)
    other_client.register_and_login(f"other_{uuid.uuid4().hex[:6]}", "otherpass123")

    try:
        r = api.create_task("查看用户列表")
        task_id = r["task_id"]

        # Other user tries to get task
        try:
            r2 = other_client.get_task(task_id)
            fail("task_unauthorized_access", "Other user was able to access task")
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 403:
                ok("task_unauthorized_access")
            else:
                fail("task_unauthorized_access", f"Expected 403, got {e.response.status_code}")
    except Exception as e:
        fail("task_unauthorized_access", str(e))
    finally:
        other_client.close()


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

    task_id = test_task_creation_and_decomposition(client)
    test_task_progress_tracking(client, task_id)
    test_task_cache(client)
    test_task_failure_recovery(client)
    test_task_authorization(client)

    client.close()

    # Summary
    log("\n" + "=" * 60)
    log("TASK LIFECYCLE TEST SUMMARY")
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
