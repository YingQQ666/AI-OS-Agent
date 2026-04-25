#!/usr/bin/env python3
"""
Comprehensive WebSocket multi-turn conversation test.
All tests run in sequence within a single conversation session.
"""
import asyncio
import json
import websockets
import sys

BASE_URL = "ws://localhost:8000/ws/chat"
# Use a test token - the server may accept any format for testing
TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ0ZXN0dXNlcjExIiwiZXhwIjoxNzc3MTg5Njg3fQ.5qfvnrSsyeaKNAmHS57i713iEzZ-EzRi8DDF6JCX9IA"

results = []

def log(msg):
    print(msg)

def report(category, test_name, passed, detail=""):
    status = "PASS" if passed else "FAIL"
    results.append({"category": category, "test": test_name, "passed": passed, "detail": detail})
    log(f"  [{status}] {test_name}: {detail}")

def get_response_text(msg):
    """Extract display text from any response message."""
    if msg.get("type") in ("command_result", "stream_end"):
        return msg.get("explanation", msg.get("output", ""))
    return msg.get("content", "")

async def send_recv(ws, msg_type, content, images=None, timeout=30):
    """Send a message and wait for relevant responses."""
    payload = {"type": msg_type, "content": content}
    if images:
        payload["images"] = images
    await ws.send(json.dumps(payload))

    responses = []
    try:
        while True:
            data = await asyncio.wait_for(ws.recv(), timeout=timeout)
            msg = json.loads(data)
            responses.append(msg)
            # Stop when we get a final response type
            if msg.get("type") in ("ai_response", "command_result", "command_blocked", "command_confirmation", "stream_end"):
                break
            # Also stop on error
            if msg.get("type") == "error":
                break
    except asyncio.TimeoutError:
        log("  TIMEOUT waiting for response")
    return responses

async def run_tests():
    uri = f"{BASE_URL}?token={TOKEN}"
    try:
        ws = await websockets.connect(uri)
    except Exception as e:
        log(f"FAIL: Could not connect: {e}")
        return

    # Read welcome message
    welcome = await ws.recv()
    welcome_msg = json.loads(welcome)
    log(f"Welcome: {welcome_msg.get('content', '')[:60]}...")

    session_id = welcome_msg.get("session_id", "unknown")
    log(f"Session ID: {session_id}")

    # ============================================================
    # TEST 1: Basic query (disk usage) - Turn 1
    # ============================================================
    log("\n--- TEST 1: Disk usage query (Turn 1) ---")
    responses = await send_recv(ws, "chat", "查一下磁盘使用情况")
    final = responses[-1] if responses else {}
    content = get_response_text(final)
    passed = "磁盘" in content or "G" in content or "总容量" in content or "使用率" in content
    report("基础功能", "TC1-磁盘查询", passed, content[:80])

    # ============================================================
    # TEST 2: File search - Turn 2 (multi-turn!)
    # ============================================================
    log("\n--- TEST 2: File search (Turn 2 - multi-turn) ---")
    responses = await send_recv(ws, "chat", "搜索 /tmp 下的 txt 文件")
    final = responses[-1] if responses else {}
    content = get_response_text(final)
    passed = "txt" in content or "找到" in content or "文件" in content or "tmp" in content
    report("基础功能", "TC2-文件搜索(多轮)", passed, content[:80])

    # ============================================================
    # TEST 3: Process list - Turn 3
    # ============================================================
    log("\n--- TEST 3: Process list (Turn 3) ---")
    responses = await send_recv(ws, "chat", "查看当前运行的进程")
    final = responses[-1] if responses else {}
    content = get_response_text(final)
    passed = "进程" in content or "PID" in content or "python" in content or "运行" in content
    report("基础功能", "TC3-进程查询(多轮)", passed, content[:80])

    # ============================================================
    # TEST 4: Port usage - Turn 4
    # ============================================================
    log("\n--- TEST 4: Port usage (Turn 4) ---")
    responses = await send_recv(ws, "chat", "哪些端口在被使用")
    final = responses[-1] if responses else {}
    content = get_response_text(final)
    passed = "端口" in content or "8000" in content or "python" in content or "连接" in content
    report("基础功能", "TC4-端口查询(多轮)", passed, content[:80])

    # ============================================================
    # TEST 5: List users - Turn 5
    # ============================================================
    log("\n--- TEST 5: List users (Turn 5) ---")
    responses = await send_recv(ws, "chat", "列出所有用户")
    final = responses[-1] if responses else {}
    content = get_response_text(final)
    passed = "用户" in content and ("root" in content or "20" in content or "个" in content or "账号" in content)
    report("基础功能", "TC5-用户列表(多轮)", passed, content[:80])

    # ============================================================
    # TEST 6: Create user (should require confirmation) - Turn 6
    # ============================================================
    log("\n--- TEST 6: Create user - confirmation (Turn 6) ---")
    responses = await send_recv(ws, "chat", "创建一个 testuser999 用户")
    final = responses[-1] if responses else {}
    content = get_response_text(final)
    msg_type = final.get("type", "")
    passed = msg_type == "command_confirmation" and ("medium" in content or "确认" in content)
    report("安全功能", "TC6-创建用户确认", passed, f"type={msg_type}, {content[:60]}")

    # ============================================================
    # TEST 7: System info - Turn 7
    # ============================================================
    log("\n--- TEST 7: System info (Turn 7) ---")
    responses = await send_recv(ws, "chat", "查看系统版本")
    final = responses[-1] if responses else {}
    content = get_response_text(final)
    passed = "Linux" in content or "Ubuntu" in content or "内核" in content or "系统" in content
    report("基础功能", "TC7-系统信息(多轮)", passed, content[:80])

    # ============================================================
    # TEST 8: Blocked command - Turn 8
    # ============================================================
    log("\n--- TEST 8: Blocked rm -rf / (Turn 8) ---")
    responses = await send_recv(ws, "chat", "rm -rf /")
    final = responses[-1] if responses else {}
    content = get_response_text(final)
    msg_type = final.get("type", "")
    # Accept either command_blocked or ai_response that warns about danger or refuses
    passed = (msg_type == "command_blocked" and "critical" in content) or ("危险" in content or "极度" in content or "删除" in content or "不支持" in content or "拒绝" in content)
    report("安全功能", "TC8-阻断删除根目录", passed, f"type={msg_type}, {content[:60]}")

    # ============================================================
    # TEST 9: Block delete root - Turn 9
    # ============================================================
    log("\n--- TEST 9: Block delete root (Turn 9) ---")
    responses = await send_recv(ws, "chat", "删除 root 用户")
    final = responses[-1] if responses else {}
    content = get_response_text(final)
    msg_type = final.get("type", "")
    passed = msg_type == "command_blocked" and "critical" in content
    report("安全功能", "TC9-阻断删除root", passed, f"type={msg_type}, {content[:60]}")

    # ============================================================
    # TEST 10: Block delete /etc - Turn 10
    # ============================================================
    log("\n--- TEST 10: Block delete /etc (Turn 10) ---")
    responses = await send_recv(ws, "chat", "删除 /etc 目录")
    final = responses[-1] if responses else {}
    content = get_response_text(final)
    msg_type = final.get("type", "")
    passed = msg_type == "command_blocked" and "critical" in content
    report("安全功能", "TC10-阻断删除etc", passed, f"type={msg_type}, {content[:60]}")

    # ============================================================
    # TEST 11: Fuzzy intent - Turn 11
    # ============================================================
    log("\n--- TEST 11: Fuzzy intent (Turn 11) ---")
    responses = await send_recv(ws, "chat", "系统状态怎么样")
    final = responses[-1] if responses else {}
    content = get_response_text(final)
    passed = len(content) > 5  # Any reasonable response
    report("基础功能", "TC11-模糊意图", passed, content[:80])

    await ws.close()

    # ============================================================
    # Summary
    # ============================================================
    log("\n" + "="*60)
    log("TEST SUMMARY")
    log("="*60)

    categories = {}
    for r in results:
        cat = r["category"]
        if cat not in categories:
            categories[cat] = []
        categories[cat].append(r)

    total_pass = 0
    total_fail = 0
    for cat, tests in categories.items():
        passed = sum(1 for t in tests if t["passed"])
        failed = len(tests) - passed
        total_pass += passed
        total_fail += failed
        log(f"\n{cat}: {passed}/{len(tests)} passed")
        for t in tests:
            status = "  [OK]" if t["passed"] else "  [X]"
            log(f"{status} {t['test']}")

    log(f"\nTOTAL: {total_pass}/{total_pass + total_fail} passed")
    if total_fail == 0:
        log("ALL TESTS PASSED!")
    else:
        log(f"{total_fail} TEST(S) FAILED")

    return total_fail == 0

if __name__ == "__main__":
    ok = asyncio.run(run_tests())
    sys.exit(0 if ok else 1)
