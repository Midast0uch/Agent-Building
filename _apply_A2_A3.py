"""Apply A2 (re-edit on failure) and A3 (record_edit prereq for terminal)."""
p = r'C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py'
with open(p, encoding='utf-8') as f:
    t = f.read()

# === A2: Modify post-execution block to handle verify failures ===
old_post = '''            # ── Paired tree operations (after execution) ──
            if tree and result:
                if name == "record_edit":
                    tree.mark_recorded(file_path)
                elif name == "record_test" and arguments.get("result") == "pass":
                    tree.mark_terminal(file_path)
                tree.increment_turn()'''

new_post = '''            # ── Paired tree operations (after execution) ──
            if tree and result:
                if name == "record_edit":
                    tree.mark_recorded(file_path)
                elif name == "record_test":
                    # A2: Only advance to TERMINAL on "pass". Fail stays in REFLECT.
                    # A3: Check record_edit exists before marking terminal.
                    test_result = arguments.get("result", "")
                    if test_result == "pass":
                        # A3: verify record_edit exists for this file in current session
                        if self.mcm.events:
                            last_recorded = self.mcm.events.get_last_recorded_hash(file_path)
                            if last_recorded is None:
                                # No record_edit found — override prescriptive
                                validation.prescriptive_next = (
                                    f"⚠️  No record_edit found for {file_path}. "
                                    f"Call record_edit('{file_path}') first, "
                                    f"then record_test('{file_path}', 'pass')."
                                )
                            else:
                                tree.mark_terminal(file_path)
                        else:
                            tree.mark_terminal(file_path)
                    else:
                        # A2: record_test(fail) — don't advance, guide re-edit
                        validation.prescriptive_next = (
                            f"record_test() indicated failure for {file_path}. "
                            f"Re-edit {file_path} and ensure tests pass before recording a 'pass'."
                        )
                elif name == "run_command":
                    # A2: Detect test failure from exit code
                    try:
                        if result and result[0].text:
                            run_data = json.loads(result[0].text)
                            exit_code = run_data.get("exit_code", 0)
                            if exit_code != 0:
                                validation.prescriptive_next = (
                                    f"Tests failed (exit {exit_code}). "
                                    f"Correct the issue in {file_path} (edit_file) and re-verify."
                                )
                    except Exception:
                        pass
                tree.increment_turn()'''

t = t.replace(old_post, new_post)
print("A2 + A3 post-execution updated")

with open(p, 'w', encoding='utf-8') as f:
    f.write(t)

print("Done")
