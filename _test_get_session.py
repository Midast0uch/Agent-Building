"""Test that get_session connects to the existing database."""
import sys, os, asyncio, json

# Patch sys.path to find SDK
SDK = r"C:\Users\midas\mcm-sdk-phase5"
sys.path.insert(0, SDK)

# Use correct DB path
DB_PATH = r"C:\Users\midas\AGENT\data\databases\coordinates.db"
print(f"DB exists: {os.path.isfile(DB_PATH)}")
print(f"DB size: {os.path.getsize(DB_PATH)} bytes")

from mcm.mcp import MCMMcpServer

async def test():
    # Test 1: Server init with explicit path
    print("\n--- Test 1: Init with explicit --db ---")
    try:
        server = MCMMcpServer(db_path=DB_PATH)
        print(f"Resolved path: {server._db_path}")
        print("Init OK")
    except Exception as e:
        print(f"Init FAILED: {e}")
        return

    # Test 2: Direct get_session via handler
    print("\n--- Test 2: get_session via _handle_tool ---")
    try:
        result = await server._handle_tool("get_session", {"compact": False})
        text = result[0].text if result else ""
        # Check it has real data
        checks = [
            "mode" in text or "NBL" in text or "vector" in text or "landmark" in text.lower() or "session" in text.lower(),
        ]
        print(f"Has real NBL data: {checks[0]}")
        print(f"Response preview (first 500 chars):")
        print(text[:500])
    except Exception as e:
        print(f"get_session FAILED: {e}")

    # Test 3: Init with MCM_DB_PATH env var
    print("\n--- Test 3: Init with MCM_DB_PATH env var ---")
    old_env = os.environ.get("MCM_DB_PATH")
    os.environ["MCM_DB_PATH"] = DB_PATH
    try:
        server2 = MCMMcpServer()
        print(f"Resolved path: {server2._db_path}")
        print("Env var init OK")
    except Exception as e:
        print(f"Env var init FAILED: {e}")
    finally:
        if old_env:
            os.environ["MCM_DB_PATH"] = old_env
        else:
            del os.environ["MCM_DB_PATH"]

    # Test 4: Init without any DB should fail
    print("\n--- Test 4: Init without DB (should fail) ---")
    old_env = os.environ.get("MCM_DB_PATH")
    if "MCM_DB_PATH" in os.environ:
        del os.environ["MCM_DB_PATH"]
    try:
        # Change CWD to somewhere that doesn't have a db
        old_cwd = os.getcwd()
        os.chdir(os.path.dirname(SDK))  # Should find DB via project discovery
        try:
            server3 = MCMMcpServer()
            print(f"Discovered: {server3._db_path}")
        except FileNotFoundError as e:
            print(f"Correctly failed: {e}")
        finally:
            os.chdir(old_cwd)
    finally:
        if old_env:
            os.environ["MCM_DB_PATH"] = old_env

asyncio.run(test())
print("\nDone")
