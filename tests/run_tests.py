"""Agent capability and cascade test runner.

Supports running individual test suites or all suites in cascade order.
Can auto-start/stop the server for isolated testing.

Usage:
    # Run all suites (server must be running)
    cd /home/ubuntu/claude_home/hackathon_agent/server
    PYTHONPATH=server:$PYTHONPATH ./.venv/bin/python ../tests/run_tests.py

    # Run specific suite
    PYTHONPATH=server:$PYTHONPATH ./.venv/bin/python ../tests/run_tests.py --suite basic

    # Auto-start server
    PYTHONPATH=server:$PYTHONPATH ./.venv/bin/python ../tests/run_tests.py --auto-start

Available suites:
    basic       - Basic requirement execution, risk handling, edge cases
    env         - Environment awareness and decision-making
    websocket   - WebSocket end-to-end cascade
    confirm     - HTTP confirmation flow cascade
    task        - Task orchestration full lifecycle
    all         - Run all suites in dependency order
"""

import sys
import os
import argparse
import subprocess
import time
import signal

# Ensure server app is importable
sys.path.insert(0, "/home/ubuntu/claude_home/hackathon_agent/server")

BASE_URL = os.environ.get("TEST_SERVER_URL", "http://localhost:8000")
SERVER_START_TIMEOUT = 10


class Colors:
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    RESET = "\033[0m"


def log(msg, color=None):
    if color:
        print(f"{color}{msg}{Colors.RESET}")
    else:
        print(msg)


def check_server() -> bool:
    """Check if the server is running."""
    try:
        import httpx
        r = httpx.get(f"{BASE_URL}/health", timeout=5)
        return r.status_code == 200
    except Exception:
        return False


def start_server() -> subprocess.Popen:
    """Start the server in a subprocess."""
    log("Starting server...", Colors.BLUE)
    venv_python = "/home/ubuntu/claude_home/hackathon_agent/server/.venv/bin/python"
    proc = subprocess.Popen(
        [venv_python, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"],
        cwd="/home/ubuntu/claude_home/hackathon_agent/server",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    # Wait for server to be ready
    for _ in range(SERVER_START_TIMEOUT):
        if check_server():
            log(f"Server started (PID: {proc.pid})", Colors.GREEN)
            return proc
        time.sleep(1)

    log("Server failed to start within timeout", Colors.RED)
    proc.terminate()
    return None


def stop_server(proc: subprocess.Popen):
    """Stop the server subprocess."""
    if proc:
        log(f"Stopping server (PID: {proc.pid})...", Colors.BLUE)
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        log("Server stopped", Colors.GREEN)


def run_suite(suite_name: str) -> dict:
    """Run a single test suite and return results."""
    suite_map = {
        "basic": "test_agent_capabilities.py",
        "env": "test_environment_awareness.py",
        "websocket": "test_websocket_cascade.py",
        "confirm": "test_confirmation_cascade.py",
        "task": "test_task_lifecycle.py",
        "clarity": "test_feedback_clarity.py",
        "risk": "test_risk_explanation.py",
        "continuity": "test_interaction_continuity.py",
    }

    if suite_name not in suite_map:
        log(f"Unknown suite: {suite_name}", Colors.RED)
        return {"name": suite_name, "passed": 0, "failed": 1, "errors": ["Unknown suite"]}

    test_file = os.path.join("/home/ubuntu/claude_home/hackathon_agent/tests", suite_map[suite_name])
    if not os.path.exists(test_file):
        log(f"Test file not found: {test_file}", Colors.RED)
        return {"name": suite_name, "passed": 0, "failed": 1, "errors": [f"File not found: {test_file}"]}

    log(f"\n{'='*60}", Colors.BLUE)
    log(f"Running suite: {suite_name}", Colors.BLUE)
    log(f"{'='*60}", Colors.BLUE)

    venv_python = "/home/ubuntu/claude_home/hackathon_agent/server/.venv/bin/python"
    env = os.environ.copy()
    env["PYTHONPATH"] = "server:/home/ubuntu/claude_home/hackathon_agent/server/.venv/lib/python3.11/site-packages"

    result = subprocess.run(
        [venv_python, test_file],
        cwd="/home/ubuntu/claude_home/hackathon_agent",
        capture_output=True,
        text=True,
        env=env,
    )

    print(result.stdout)
    if result.stderr:
        print(result.stderr, file=sys.stderr)

    # Parse results from output
    passed = 0
    failed = 0
    errors = []

    for line in result.stdout.split("\n"):
        if "[PASS]" in line:
            passed += 1
        elif "[FAIL]" in line:
            failed += 1
            errors.append(line.strip())

    # Also check pytest-style output
    if passed == 0 and failed == 0:
        for line in result.stdout.split("\n"):
            if " passed" in line:
                try:
                    passed = int(line.split(" passed")[0].split()[-1])
                except (ValueError, IndexError):
                    pass
            if " failed" in line:
                try:
                    failed = int(line.split(" failed")[0].split()[-1])
                except (ValueError, IndexError):
                    pass

    success = result.returncode == 0 and failed == 0
    return {
        "name": suite_name,
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "success": success,
        "returncode": result.returncode,
    }


def run_all_suites(auto_start: bool = False) -> bool:
    """Run all test suites in cascade order."""
    server_proc = None

    if auto_start:
        if not check_server():
            server_proc = start_server()
            if not server_proc:
                return False
    elif not check_server():
        log("Server is not running. Use --auto-start to start it automatically.", Colors.YELLOW)
        return False

    # Run suites in dependency order
    suite_order = ["basic", "env", "confirm", "task", "websocket", "clarity", "risk", "continuity"]
    results = []
    all_passed = True

    for suite in suite_order:
        result = run_suite(suite)
        results.append(result)
        if not result["success"]:
            all_passed = False

    if server_proc:
        stop_server(server_proc)

    # Print final summary
    log("\n" + "=" * 60, Colors.BLUE)
    log("CASCADE TEST FINAL SUMMARY", Colors.BLUE)
    log("=" * 60, Colors.BLUE)

    total_passed = 0
    total_failed = 0

    for r in results:
        status = Colors.GREEN + "PASS" if r["success"] else Colors.RED + "FAIL"
        log(f"  {r['name']:12s} | {status}{Colors.RESET} | passed={r['passed']} failed={r['failed']}")
        total_passed += r["passed"]
        total_failed += r["failed"]

    log(f"\nTotal: passed={total_passed} failed={total_failed}", Colors.BLUE)

    if all_passed:
        log("\nAll suites passed!", Colors.GREEN)
    else:
        log("\nSome suites failed.", Colors.RED)

    return all_passed


def main():
    parser = argparse.ArgumentParser(description="Agent cascade test runner")
    parser.add_argument(
        "--suite",
        choices=["basic", "env", "websocket", "confirm", "task", "clarity", "risk", "continuity", "all"],
        default="all",
        help="Test suite to run (default: all)",
    )
    parser.add_argument(
        "--auto-start",
        action="store_true",
        help="Automatically start the server before testing",
    )
    args = parser.parse_args()

    if args.suite == "all":
        success = run_all_suites(auto_start=args.auto_start)
    else:
        server_proc = None
        if args.auto_start and not check_server():
            server_proc = start_server()
            if not server_proc:
                sys.exit(1)

        result = run_suite(args.suite)

        if server_proc:
            stop_server(server_proc)

        success = result["success"]

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
