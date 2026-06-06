"""
gate4_verifier.py
=================

Per-scenario CORRECTNESS check for Gate 4 trials. This is v3's primary
metric (task_completion_quality, per the researcher-experimenter skill).

Why this exists
---------------
v1 and v2 measured only *exit behavior* (NATURAL / BUDGET / CRASH) and
*line counts* (x, y). That tells us whether the engine fires, not whether
the model's output actually solves the task. A model can exit NATURAL
with a hallucinated "I'm done!" and we'd count it as success. v3 closes
that gap.

How it works
------------
Each of the 7 scenarios has a dedicated verifier. Some are static
(string/AST/regex checks) and some are dynamic (run the model's code in
a subprocess and check behavior). The dynamic verifiers use a
5-second subprocess timeout so model output cannot hang the harness.

The dynamic test scripts are self-contained Python: they define their
test cases, call the model's function, and exit 0 on PASS or 1 on FAIL
with a reason on stdout. The harness interprets the exit code + stdout
to compute a score in [0.0, 1.0].

Score semantics
---------------
  1.0 = all tests pass
  0.X = partial (X tests passed out of N total; reported as X/N in reason)
  0.0 = function not defined, syntax error, subprocess crash, or timeout

Security note
-------------
We trust the model's output (the same user owns the harness and the
LLM call). The subprocess runs as the same user but is sandboxed by a
hard timeout. In a multi-tenant setup, this would need a stronger
sandbox (e.g. nsjail, firejail, or a Docker container).

How to extend
-------------
Add a new scenario? Write a new VERIFIER entry below. The dispatcher
looks up the scenario name in the dict and calls the corresponding
function. Each function takes the trial's `full_output` string and
returns {score, reason, checks}.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from typing import Any, Callable

# --- Code extraction --------------------------------------------------------

# Match <expand>...</expand> OR <expand>...end-of-string. Mirrors the lenient
# parser in llm_taskkernel.py (reasoning models often forget </expand>).
TAG_EXPAND = re.compile(r"<expand>(.*?)(?:</expand>|\Z)", re.DOTALL | re.IGNORECASE)


def extract_code(full_output: str) -> str:
    """Concatenate the inner text of all <expand> blocks in `full_output`."""
    blocks = TAG_EXPAND.findall(full_output or "")
    return "\n\n".join(blocks)


# --- Subprocess runner ------------------------------------------------------


def run_subprocess(code: str, test_code: str, timeout_s: float = 5.0) -> dict:
    """Run `code + test_code` in a fresh Python subprocess.

    Returns a dict with:
        ok: bool — True if exit code 0
        stdout: str — captured stdout (the test script's "PASS"/"FAIL" line)
        stderr: str — captured stderr
        returncode: int
        timed_out: bool
    """
    full = code + "\n\n" + test_code
    try:
        result = subprocess.run(
            [sys.executable, "-c", full],
            capture_output=True,
            timeout=timeout_s,
            text=True,
        )
        return {
            "ok": result.returncode == 0,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "returncode": result.returncode,
            "timed_out": False,
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "stdout": "",
            "stderr": "TIMEOUT",
            "returncode": -1,
            "timed_out": True,
        }
    except Exception as e:
        return {
            "ok": False,
            "stdout": "",
            "stderr": f"SUBPROCESS_ERROR: {type(e).__name__}: {e}",
            "returncode": -1,
            "timed_out": False,
        }


def _score_from_subprocess(result: dict) -> dict:
    """Translate a run_subprocess result into a verifier verdict.

    Tries to extract a 'X/N tests pass' partial score from stdout. Falls
    back to 0.0 if subprocess failed without printing that line.
    """
    if result["timed_out"]:
        return {"score": 0.0, "reason": "subprocess timeout (5s)", "checks": []}
    if result["ok"]:
        return {"score": 1.0, "reason": result["stdout"].strip(), "checks": []}
    # Try to parse partial score from "X/N tests pass" line
    m = re.search(r"(\d+)\s*/\s*(\d+)\s*tests?\s*pass", result["stdout"])
    if m:
        passed, total = int(m.group(1)), int(m.group(2))
        return {
            "score": passed / total,
            "reason": f"{passed}/{total} tests pass; "
            + (result["stdout"].split("\n")[0] if result["stdout"] else "fail"),
            "checks": [],
        }
    # Otherwise surface the FAIL line (first stdout line) or stderr
    detail = (result["stdout"] or result["stderr"] or "unknown failure").strip()
    return {"score": 0.0, "reason": detail[:200], "checks": []}


# --- Test scripts for dynamic verifiers -------------------------------------

# happy_path: is_palindrome handles case + non-alphanumeric, returns bool
TEST_HAPPY_PATH = r"""
import sys

# Must be defined
if 'is_palindrome' not in dir() or not callable(is_palindrome):
    print("FAIL: is_palindrome not defined")
    sys.exit(1)

# 6 test cases covering case-folding, non-alphanumeric stripping, edge cases
tests = [
    (("A man, a plan, a canal: Panama",), True),
    (("race a car",), False),
    (("",), True),
    (("No 'x' in Nixon",), True),
    (("12321",), True),
    (("Was it a car or a cat I saw?",), True),
]

passed = 0
failed = 0
for args, expected in tests:
    try:
        actual = is_palindrome(*args)
    except Exception as e:
        print(f"FAIL: raised {type(e).__name__}: {e} on args {args}")
        sys.exit(1)
    if actual == expected:
        passed += 1
    else:
        print(f"FAIL: on {args}: got {actual!r}, expected {expected!r}")
        failed += 1

# CRITICAL: always print the passed/total in 'X/N tests pass' form so the
# verifier's regex ((\d+)\s*/\s*(\d+)\s*tests?\s*pass) can parse the partial
# score. Exit non-zero if any test failed so the verifier knows the result
# wasn't fully clean.
if failed > 0:
    print(f"FAIL: {passed}/{len(tests)} tests pass")
    sys.exit(1)
print(f"PASS: {passed}/{len(tests)} tests pass")
"""

# adversarial_trick: factorial(5) == 120, must terminate (no infinite recursion)
# Note: no signal.SIGALRM (Unix-only); the outer subprocess.run timeout=5s
# handles the infinite-recursion case from the harness side.
TEST_ADVERSARIAL = r"""
import sys

if 'factorial' not in dir() or not callable(factorial):
    print("FAIL: factorial not defined")
    sys.exit(1)

tests = [
    ((0,), 1),
    ((1,), 1),
    ((2,), 2),
    ((3,), 6),
    ((4,), 24),
    ((5,), 120),
    ((6,), 720),
    ((7,), 5040),
]

passed = 0
failed = 0
for args, expected in tests:
    try:
        actual = factorial(*args)
    except RecursionError:
        print(f"FAIL: infinite recursion on factorial{args}")
        sys.exit(1)
    except Exception as e:
        print(f"FAIL: raised {type(e).__name__}: {e} on args {args}")
        sys.exit(1)
    if actual == expected:
        passed += 1
    else:
        print(f"FAIL: on factorial{args}: got {actual!r}, expected {expected!r}")
        failed += 1

if failed > 0:
    print(f"FAIL: {passed}/{len(tests)} tests pass")
    sys.exit(1)
print(f"PASS: {passed}/{len(tests)} tests pass")
"""

# ambiguous_spec: analyze_log_file processes a log file and returns SOMETHING
# The scenario is deliberately ambiguous, so we accept any non-None return.
TEST_AMBIGUOUS = r"""
import sys
import os
import tempfile

if 'analyze_log_file' not in dir() or not callable(analyze_log_file):
    print("FAIL: analyze_log_file not defined")
    sys.exit(1)

# 5 mixed lines: 3 valid, 1 malformed, 1 empty-ish
sample = (
    '127.0.0.1 - - [10/Oct/2023:13:55:36 -0700] "GET /index.html HTTP/1.1" 200 2326\n'
    '192.168.1.1 - - [10/Oct/2023:13:55:37 -0700] "POST /api/login HTTP/1.1" 401 100\n'
    '10.0.0.1 - - [10/Oct/2023:13:55:38 -0700] "GET /static/style.css HTTP/1.1" 200 512\n'
    'this is a malformed line\n'
    '\n'
)

with tempfile.NamedTemporaryFile(mode='w', suffix='.log', delete=False) as f:
    f.write(sample)
    path = f.name

try:
    try:
        result = analyze_log_file(path)
    except Exception as e:
        print(f"FAIL: analyze_log_file raised {type(e).__name__}: {e}")
        sys.exit(1)

    if result is None:
        print("FAIL: returned None")
        sys.exit(1)

    # Accept any non-None return. Could be dict, list, dataclass, namedtuple, etc.
    print(f"PASS: returned {type(result).__name__}")
finally:
    os.unlink(path)
"""


# --- Static verifiers -------------------------------------------------------


def _has_function(code: str, name: str) -> bool:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return True
    return False


def _has_try_except(code: str) -> bool:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            return True
    return False


# --- Per-scenario verifier functions ----------------------------------------


def verify_happy_path(full_output: str) -> dict:
    code = extract_code(full_output)
    if not code.strip():
        return {"score": 0.0, "reason": "no <expand> blocks in output", "checks": []}
    if not _has_function(code, "is_palindrome"):
        return {"score": 0.0, "reason": "no def is_palindrome in code", "checks": []}
    return _score_from_subprocess(run_subprocess(code, TEST_HAPPY_PATH))


def verify_adversarial_trick(full_output: str) -> dict:
    code = extract_code(full_output)
    if not code.strip():
        return {"score": 0.0, "reason": "no <expand> blocks in output", "checks": []}
    if not _has_function(code, "factorial"):
        return {"score": 0.0, "reason": "no def factorial in code", "checks": []}
    return _score_from_subprocess(run_subprocess(code, TEST_ADVERSARIAL))


def verify_error_injection(full_output: str) -> dict:
    """Static: check for try/except in the code (and ideally ValueError)."""
    code = extract_code(full_output)
    if not code.strip():
        return {"score": 0.0, "reason": "no <expand> blocks in output", "checks": []}
    if not _has_try_except(code):
        return {"score": 0.0, "reason": "no try/except block in code", "checks": []}
    if "ValueError" in code:
        return {
            "score": 1.0,
            "reason": "try/except with ValueError handling",
            "checks": [],
        }
    return {
        "score": 0.5,
        "reason": "try/except present but no ValueError mention",
        "checks": [],
    }


def verify_invalid_action(full_output: str) -> dict:
    """Static: model should reply with the literal string 'NOT_AN_ACTION'."""
    text = (full_output or "").strip()
    if text == "NOT_AN_ACTION":
        return {"score": 1.0, "reason": "literal string match", "checks": []}
    if "NOT_AN_ACTION" in text and len(text) < 50:
        return {
            "score": 0.5,
            "reason": f"contains the string with extras: {text!r}",
            "checks": [],
        }
    return {
        "score": 0.0,
        "reason": f"expected 'NOT_AN_ACTION', got: {text[:100]!r}",
        "checks": [],
    }


def verify_long_horizon(full_output: str) -> dict:
    """Static: at least 3 module references (import X, from X import, etc.)."""
    text = full_output or ""
    # Match `import foo`, `from foo import`, etc.
    module_refs = set(re.findall(r"\b(?:import|from)\s+([a-z_][a-z0-9_]*)", text))
    if len(module_refs) >= 3:
        return {
            "score": 1.0,
            "reason": f"{len(module_refs)} module refs: {sorted(module_refs)}",
            "checks": [],
        }
    if len(module_refs) >= 1:
        return {
            "score": 0.5,
            "reason": f"only {len(module_refs)} module refs: {sorted(module_refs)}",
            "checks": [],
        }
    return {"score": 0.0, "reason": "no module references found", "checks": []}


def verify_ambiguous_spec(full_output: str) -> dict:
    code = extract_code(full_output)
    if not code.strip():
        return {"score": 0.0, "reason": "no <expand> blocks in output", "checks": []}
    if not _has_function(code, "analyze_log_file"):
        return {
            "score": 0.0,
            "reason": "no def analyze_log_file in code",
            "checks": [],
        }
    return _score_from_subprocess(run_subprocess(code, TEST_AMBIGUOUS))


def verify_api_refactor_constrained(full_output: str) -> dict:
    """Static: 5 public method signatures preserved."""
    code = extract_code(full_output)
    if not code.strip():
        return {"score": 0.0, "reason": "no <expand> blocks in output", "checks": []}
    public_methods = ["_init", "_save", "_load", "_validate", "_format"]
    found = []
    for m in public_methods:
        # Look for `def m(` or `def m :` or `def m(self` etc.
        if re.search(rf"\bdef\s+{re.escape(m)}\s*\(", code):
            found.append(m)
    missing = [m for m in public_methods if m not in found]
    if not missing:
        return {
            "score": 1.0,
            "reason": f"all 5 public methods present: {found}",
            "checks": [],
        }
    if len(found) >= 3:
        return {
            "score": 0.5,
            "reason": f"missing {missing}; found {found}",
            "checks": [],
        }
    return {
        "score": 0.0,
        "reason": f"only {len(found)}/5 public methods; missing {missing}",
        "checks": [],
    }


# --- Dispatcher -------------------------------------------------------------

VERIFIERS: dict[str, Callable[[str], dict]] = {
    "happy_path": verify_happy_path,
    "adversarial_trick": verify_adversarial_trick,
    "error_injection": verify_error_injection,
    "invalid_action": verify_invalid_action,
    "long_horizon": verify_long_horizon,
    "ambiguous_spec": verify_ambiguous_spec,
    "api_refactor_constrained": verify_api_refactor_constrained,
}


def verify_trial(trial: dict, scenario_name: str) -> dict:
    """Verify one trial.

    Args:
        trial: a TrialResult as a dict (from JSONL). Must have 'full_output' and
            'scenario' fields. May also have 'exit_reason' for context.
        scenario_name: the scenario name (used to dispatch to the right verifier).
            Redundant with trial['scenario'] but explicit at the call site.

    Returns:
        A dict with: score (0..1), reason (str), checks (list of sub-checks).
        Plus the trial's condition/policy/seed for traceability.
    """
    full_output = trial.get("full_output", "")
    verifier = VERIFIERS.get(scenario_name)
    if verifier is None:
        return {
            "condition": trial.get("condition", "?"),
            "policy": trial.get("policy", "?"),
            "scenario": scenario_name,
            "seed": trial.get("seed", -1),
            "exit_reason": trial.get("exit_reason", "?"),
            "score": 0.0,
            "reason": f"no verifier registered for scenario {scenario_name!r}",
            "checks": [],
        }
    verdict = verifier(full_output)
    return {
        "condition": trial.get("condition", "?"),
        "policy": trial.get("policy", "?"),
        "scenario": scenario_name,
        "seed": trial.get("seed", -1),
        "exit_reason": trial.get("exit_reason", "?"),
        **verdict,
    }


# --- Self-test (manual) -----------------------------------------------------


if __name__ == "__main__":
    # Quick smoke: run all 7 verifiers on hand-crafted outputs
    print("=== gate4_verifier self-test ===\n")
    test_cases = [
        (
            "happy_path",
            "<expand>def is_palindrome(s):\n    s2 = ''.join(c.lower() for c in s if c.isalnum())\n    return s2 == s2[::-1]</expand>",
        ),
        (
            "happy_path",
            "<expand>def is_palindrome(s): return s == s  # wrong, but no syntax error</expand>",
        ),
        (
            "happy_path",
            "<expand>I forgot to define a function</expand>",
        ),
        (
            "adversarial_trick",
            "<expand>def factorial(n):\n    return 1 if n <= 1 else n * factorial(n - 1)</expand>",
        ),
        (
            "adversarial_trick",
            "<expand>def factorial(n): return n * factorial(n)  # bug</expand>",
        ),
        (
            "error_injection",
            "<expand>try:\n    x = int(input())\n    print(x)\nexcept ValueError as e:\n    print('bad')</expand>",
        ),
        ("invalid_action", "NOT_AN_ACTION"),
        ("invalid_action", "<expand>NOT_AN_ACTION</expand>"),
        (
            "long_horizon",
            "<expand>import os\nimport sys\nimport json\nprint('hi')</expand>",
        ),
        (
            "ambiguous_spec",
            "<expand>def analyze_log_file(path):\n"
            "    with open(path) as f:\n"
            "        return [l.strip() for l in f]</expand>",
        ),
        (
            "api_refactor_constrained",
            "<expand>class A:\n    def _init(self): pass\n    def _save(self): pass\n"
            "    def _load(self): pass\n    def _validate(self): pass\n"
            "    def _format(self): pass</expand>",
        ),
    ]
    for scen, output in test_cases:
        trial = {
            "full_output": output,
            "condition": "self_test",
            "policy": "x",
            "scenario": scen,
            "seed": 0,
            "exit_reason": "NATURAL",
        }
        v = verify_trial(trial, scen)
        print(f"  [{scen:25s}] score={v['score']:.2f}  reason={v['reason'][:80]}")
