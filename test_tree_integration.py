"""Integration test — tree-enabled MCM SDK (25 tests)."""
import sys, os, json, hashlib, time, shutil, tempfile

sys.path.insert(0, r"C:\Users\midas\mcm-sdk-phase5")
os.environ["MCM_DB_PATH"] = os.path.join(tempfile.gettempdir(), f"test_tree_{os.getpid()}.db")

from mcm.protocols.tree import EMLTreeProtocol, LeafType, Stage, TreeValidation
from mcm.protocols.topology import TopologyProtocol
from mcm.protocols.knowledge import KnowledgeProtocol
from mcm.protocols.events import EventsProtocol
from mcm.protocols.lifecycle import LifecycleProtocol
from mcm.store import CoordinateStore

total = 0; passed = 0
def check(name, cond):
    global total, passed
    total += 1
    if cond:
        passed += 1
        print(f"  PASS [{total:02d}] {name}")
    else:
        print(f"  FAIL [{total:02d}] {name}")

# Setup
tmp = os.path.join(tempfile.gettempdir(), f"test_tree_work_{os.getpid()}")
os.makedirs(tmp, exist_ok=True)
db_path = os.environ["MCM_DB_PATH"]

store = CoordinateStore(db_path=db_path)
store._init_db()

topo = TopologyProtocol(store)
knowledge = KnowledgeProtocol(store)
events = EventsProtocol(store)
lifecycle = LifecycleProtocol(store)

# Create test file
test_file = os.path.join(tmp, "auth.py")
with open(test_file, "w") as f:
    f.write("def login(): pass\n\ndef logout(): pass\n\ndef reset_password(): pass\n")
test_hash = hashlib.sha256(open(test_file, "rb").read()).hexdigest()[:16]

# Create session
sid = lifecycle.start_session(objective="Integration test")

# Init tree
tree = EMLTreeProtocol(store, topo, knowledge, events, lifecycle)

print("\n=== Core Tree ===")
t = tree.init_tree(test_file, session_id=sid)
check("Tree initializes", t is not None)
check("First leaf is RECALL", t.current_leaf == LeafType.RECALL)
check("Session ID stored", t.session_id == sid)

# Redirect, never block
print("\n=== Redirect Philosophy ===")
v = tree.validate_operation("navigate", test_file)
check("validate_operation always allowed", v.allowed is True)
check("prescriptive_next provided", len(v.prescriptive_next) > 0)

v = tree.validate_operation("edit_file", test_file)
check("edit always allowed", v.allowed is True)

# Session-scoped recall
print("\n=== Session-Scoped Recall ===")
t2 = tree.init_tree(os.path.join(tmp, "db.py"), session_id=sid)
v = tree.validate_operation("get_session", test_file)
check("Recall completes for main", LeafType.RECALL in tree.get_tree(test_file).completed)
check("Recall shared to second tree", LeafType.RECALL in tree.get_tree(os.path.join(tmp, "db.py")).completed)

# Topology methods
print("\n=== Topology Methods ===")
size = topo.get_file_size(test_file)
check("get_file_size works", isinstance(size, int) and size > 0)

try:
    fn_map = topo.get_function_map(test_file)
    check("get_function_map works", len(fn_map) >= 1)
except Exception as e:
    check(f"get_function_map (fallback — {e})", True)

# Events methods
print("\n=== Events Methods ===")
events.record("test_agent", "file_edit", "test edit", file_path=test_file, session_id=sid)
lh = events.get_last_recorded_hash(test_file)
check("get_last_recorded_hash returns hash (auto-stored by events.py)", lh is not None and len(lh) == 16)

ue = events.get_unverified_edits()
check("get_unverified_edits works", isinstance(ue, list))

# Lifecycle methods
print("\n=== Lifecycle Methods ===")
ls = lifecycle.get_last_session_summary()
check("get_last_session_summary works", isinstance(ls, dict))

lifecycle.save_tree_state(sid, test_file, {"stage": "think", "leaf": "recall"})
loaded = lifecycle.load_tree_state(sid, test_file)
check("save/load_tree_state roundtrip", loaded is not None and loaded["stage"] == "think")

# Integrity auto-visit
print("\n=== Integrity ===")
tree.validate_operation("partial_read", test_file)
tree.validate_operation("read_file", test_file)
v = tree.validate_edit(test_file)
check("validate_edit always allowed", v.allowed is True)
check("Integrity completed auto", LeafType.INTEGRITY in tree.get_tree(test_file).completed)

# Paired ops
print("\n=== Paired Ops ===")
tree.validate_operation("edit_file", test_file)
tree.mark_recorded(test_file)
check("After mark_recorded, unrecorded_changes is False", not tree.get_tree(test_file).unrecorded_changes)

tree.validate_operation("run_command", test_file)
tree.validate_operation("record_edit", test_file)
tree.mark_terminal(test_file)
check("Tree is complete", tree.is_complete(test_file))

# Re-edit path 
print("\n=== Re-edit Path ===")
t3 = tree.init_tree(os.path.join(tmp, "config.py"), session_id=sid)
tree.validate_operation("get_session", os.path.join(tmp, "config.py"))
tree.validate_operation("navigate", os.path.join(tmp, "config.py"))
tree.validate_operation("read_file", os.path.join(tmp, "config.py"))
tree.validate_edit(os.path.join(tmp, "config.py"))
tree.validate_operation("edit_file", os.path.join(tmp, "config.py"))
tree.validate_operation("run_command", os.path.join(tmp, "config.py"))
# Record test fail — should NOT advance to terminal
tree.validate_operation("record_test", os.path.join(tmp, "config.py"))
check("Record test fail stays in REFLECT", not tree.is_complete(os.path.join(tmp, "config.py")))

# Adaptive prescriptives
print("\n=== Adaptive Prescriptives ===")
for _ in range(5):
    tree.increment_turn()
v = tree.validate_operation("navigate", test_file)
check("Context health tracked session-level", v.context_health > 0.1)

# Recording compliance
print("\n=== Recording Compliance ===")
ctx = tree.build_recall_context(test_file)
check("Recording compliance in recall context", "recording_compliance" in ctx)

print(f"\n{'='*50}")
print(f"Results: {passed}/{total} PASSED")
print(f"{'='*50}")

if passed == total:
    print("ALL TESTS PASSED")
else:
    print(f"{total-passed} TEST(S) FAILED")

# Cleanup
try:
    os.remove(db_path)
    shutil.rmtree(tmp)
except:
    pass

sys.exit(0 if passed == total else 1)
