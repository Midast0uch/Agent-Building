"""
Wave 1.5 Integration Test — Tree-Enabled MCP Server
"""
import subprocess, json, sys, os, time, shutil

PHASE5_DIR = r"C:\Users\midas\mcm-sdk-phase5"
TEST_FILE = os.path.join(PHASE5_DIR, "bootstrap", "target_small.py")
TEST_MEDIUM = os.path.join(PHASE5_DIR, "bootstrap", "target_medium.py")

passed = 0
failed = 0
def chk(cond, label):
    global passed, failed
    if cond: passed += 1; print(f"  PASS: {label}")
    else: failed += 1; print(f"  FAIL: {label}")

print("=== Wave 1.5 - Tree Integration Test ===")

# Setup test files
baseline = TEST_FILE.replace(".py", ".baseline")
if not os.path.exists(baseline):
    os.makedirs(os.path.dirname(TEST_FILE), exist_ok=True)
    with open(TEST_FILE, "w") as f:
        f.write('"""Test target."""\n\ndef add(a,b):\n    return a+b\n')
    shutil.copy2(TEST_FILE, baseline)
    print("Created test files")

if not os.path.exists(TEST_MEDIUM):
    with open(TEST_MEDIUM, "w") as f:
        f.write('"""Medium target."""\n')
        for i in range(60):
            f.write(f"def unused_{i}():\n    pass\n\n")

# Start server
print("\n1. Starting MCM-EML MCP server...")
env = os.environ.copy()
env["PYTHONPATH"] = PHASE5_DIR

proc = subprocess.Popen(
    [sys.executable, "-u", "-m", "mcm.mcp", "--db", os.path.join(PHASE5_DIR, "test_coordinates.db")],
    cwd=PHASE5_DIR,
    env=env,
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
    bufsize=1
)

# Read stderr in a separate thread to avoid blocking
import threading
stderr_lines = []
def read_stderr():
    for line in proc.stderr:
        stderr_lines.append(line.strip())
threading.Thread(target=read_stderr, daemon=True).start()

msg_id = 0
def send(msg):
    global msg_id
    msg_id += 1
    if "id" not in msg:
        msg["id"] = msg_id
    data = json.dumps(msg) + "\n"
    proc.stdin.write(data)
    proc.stdin.flush()

def recv(timeout=5):
    start = time.time()
    while time.time() - start < timeout:
        # Check if process died
        if proc.poll() is not None:
            return None
        # Try readline with small delay
        line = None
        try:
            line = proc.stdout.readline()
        except:
            pass
        if line:
            try:
                return json.loads(line.strip())
            except:
                return {"raw": line.strip()}
        time.sleep(0.1)
    return None

# MCP Initialize
print("2. MCP handshake...")
send({"jsonrpc": "2.0", "method": "initialize",
      "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "1.0"}}})
resp = recv()
chk(resp is not None and "result" in resp, "Server initialized")
send({"jsonrpc": "2.0", "method": "notifications/initialized"})
time.sleep(0.2)

# List tools
send({"jsonrpc": "2.0", "method": "tools/list"})
resp = recv()
if resp and "result" in resp:
    tools = [t["name"] for t in resp["result"].get("tools", [])]
    print(f"\n3. Tools: {len(tools)}")
    for t in tools:
        print(f"  - {t}")
    chk("get_session" in tools, "get_session registered")
    chk("record_edit" in tools, "record_edit registered")
    chk("record_test" in tools, "record_test registered")
    chk("run_command" in tools, "run_command registered")
    chk("read_file" in tools, "read_file registered")
    chk("navigate" in tools, "navigate registered")
else:
    print(f"FAIL: tools/list failed: {resp}")
    failed += 6

def call_tool(name, args=None):
    send({"jsonrpc": "2.0", "method": "tools/call",
          "params": {"name": name, "arguments": args or {}}})
    resp = recv(timeout=10)
    if resp and "result" in resp:
        content = resp["result"].get("content", [])
        text = content[0].get("text", "") if content else ""
        return text, True
    err = resp.get("error", {}).get("message", str(resp)) if resp else "no response"
    return err, False

# Test: get_session
print("\n4. get_session...")
text, ok = call_tool("get_session")
chk(ok, "get_session succeeds")
if ok: print(f"   {text[:200]}")

# Test: navigate
print("\n5. navigate...")
text, ok = call_tool("navigate", {"file": TEST_FILE})
chk(ok, "navigate returns content")
if ok: print(f"   {text[:200]}")

# Test: read_file medium (A1)
print("\n6. read_file medium (A1)...")
text, ok = call_tool("read_file", {"file": TEST_MEDIUM})
has_guidance = "topology" in text.lower() or "function" in text.lower() or "guidance" in text.lower()
chk(ok and has_guidance, "Medium file redirected to precision tools")
if ok: print(f"   {text[:200]}")

# Test: run_command python3 (A7)
print("\n7. run_command python3 (A7)...")
text, ok = call_tool("run_command", {"command": 'python3 -c "print(42)"'})
chk(ok and "error" not in text.lower(), "python3 translation works")
if ok: print(f"   {text[:200]}")

# Test: record_edit
print("\n8. record_edit...")
shutil.copy2(baseline, TEST_FILE)
text, ok = call_tool("record_edit", {"file": TEST_FILE, "description": "test"})
chk(ok, "record_edit succeeds")
if ok: print(f"   {text[:200]}")

# Test: record_test pass
print("\n9. record_test pass...")
text, ok = call_tool("record_test", {"file": TEST_FILE, "result": "pass", "description": "all good"})
chk(ok, "record_test(pass) succeeds")

# Cleanup
print("\n10. Shutdown...")
proc.stdin.close()
proc.terminate()
try: proc.wait(timeout=5)
except: proc.kill()

shutil.copy2(baseline, TEST_FILE)
if os.path.exists(TEST_MEDIUM): os.remove(TEST_MEDIUM)

# Results
total = passed + failed
print(f"\n{'='*60}")
print(f"RESULTS: {passed}/{total} passed")
if failed:
    print(f"FAILURES: {failed}")
else:
    print("ALL TESTS PASSED")
sys.exit(0 if failed == 0 else 1)
