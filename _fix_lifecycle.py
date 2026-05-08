import sys
path = r"C:\Users\midas\mcm-sdk-phase5\mcm\protocols\lifecycle.py"
with open(path, "r", encoding="utf-8") as f:
    c = f.read()

old = (
    '                "SELECT session_number, objective, file_count, "\n'
    '                "test_count, confidence_avg, result, active_files "\n'
    '                "FROM sessions WHERE ended_at IS NOT NULL "\n'
    '                "ORDER BY session_number DESC LIMIT 1"'
)
new = (
    '                "SELECT s.session_number, s.objective, s.graph_maturity, "\n'
    '                "s.domain_confidence, s.toolpath_confidence, "\n'
    '                "COUNT(DISTINCT ce.event_id) as edit_count, "\n'
    '                "SUM(CASE WHEN ce.event_type = \'test_run\' AND ce.outcome = \'pass\' THEN 1 ELSE 0 END) as tests_passed "\n'
    '                "FROM sessions s "\n'
    '                "LEFT JOIN code_events ce ON ce.session_number = s.session_number "\n'
    '                "WHERE s.ended_at IS NOT NULL "\n'
    '                "GROUP BY s.session_id ORDER BY s.session_number DESC LIMIT 1"'
)

if old in c:
    c = c.replace(old, new)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(c)
    print("FIXED lifecycle SQL")
else:
    print("Pattern not found")
    # Debug: show what's around line 385
    lines = c.split("\n")
    for i in range(383, 392):
        if i < len(lines):
            print(f"L{i+1}: {repr(lines[i])}")
