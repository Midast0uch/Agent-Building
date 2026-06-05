"""
gate4_runner.py
===============

Gate 4 scaffold: 4-condition real-LLM experiment.

Conditions (2x2)
----------------
  1. caducean + MiniMaxAI/MiniMax-M2.5-TEE  (engine drives, frontier model, key 1)
  2. counter   + MiniMaxAI/MiniMax-M2.5-TEE  (free-running,  frontier model, key 1)
  3. caducean + google/gemma-4-31B-turbo-TEE (engine drives, smaller model, key 2)
  4. counter   + google/gemma-4-31B-turbo-TEE (free-running,  smaller model, key 2)

Why these two models?
- M2.5 (frontier, 197K ctx, $0.15/M in, $1/M out) is what the user originally asked
  for ("minimax 2.5"). The exact slug is MiniMaxAI/MiniMax-M2.5-TEE per Chutes /v1/models.
- gemma-4-31B-turbo (31B, 131K ctx, $0.13/M in, $0.38/M out) is the cheaper, smaller
  model for the size-comparison arm. Originally Mistral-Nemo-12B was chosen but
  user (2026-06-06) requested gemma-4 or qwen-3.6-27B; gemma-4 picked on cost.
- Real size delta: M2.5 (frontier) vs gemma-4-31B (~30B).

Why two separate API keys?
- The two Chutes keys share the same user account but have different scopes.
  Using one key per model size ensures key-specific rate-limits or routing are
  not confounded with the model-size signal.

Why Chutes-only (no Ollama)?
- Handoff originally used ollama.com kimi-k2.5:cloud for the second model.
  On 2026-06-06, that model was found to require a paid subscription; the
  current OLLAMA_CLOUD_KEY works for auth but the model returns 403. Pivot:
  both model sizes on Chutes.

Goal
----
Show a DISCERNIBLE difference between caducean and counter across model sizes:
- Caducean should exit naturally more often, faster, with higher quality
- Counter should either ramble (budget exit) or stop early with low quality
- The effect should hold on BOTH model sizes (the math is universal)

Run
---
    python "C:/Users/midas/AGENT/caducean_harness/_run.py" gate4 --smoke
    python "C:/Users/midas/AGENT/caducean_harness/_run.py" gate4 --seeds 3
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from env_loader import load_env
from llm_taskkernel import LLMConfig, call_llm, make_step_fn, parse_response

# Load .env immediately so subprocesses (or future edits) see it
load_env()


# --- Condition matrix -------------------------------------------------------

CONDITIONS: list[dict[str, Any]] = [
    {
        "id": "caducean_m25",
        "policy": "caducean",
        "cfg": LLMConfig(
            backend="chutes",
            model="MiniMaxAI/MiniMax-M2.5-TEE",  # confirmed via GET /v1/models
            api_key_env="CHUTES_API_KEY",
            max_tokens=400,
        ),
    },
    {
        "id": "counter_m25",
        "policy": "counter",
        "cfg": LLMConfig(
            backend="chutes",
            model="MiniMaxAI/MiniMax-M2.5-TEE",
            api_key_env="CHUTES_API_KEY",
            max_tokens=400,
        ),
    },
    {
        "id": "caducean_gemma4",
        "policy": "caducean",
        "cfg": LLMConfig(
            backend="chutes",
            model="google/gemma-4-31B-turbo-TEE",  # 31B, $0.13/M in, $0.38/M out
            api_key_env="CHUTES_API_KEY_2",  # separate key for the size confound
            max_tokens=400,
        ),
    },
    {
        "id": "counter_gemma4",
        "policy": "counter",
        "cfg": LLMConfig(
            backend="chutes",
            model="google/gemma-4-31B-turbo-TEE",
            api_key_env="CHUTES_API_KEY_2",
            max_tokens=400,
        ),
    },
]


# --- Scenarios (mirrors mock e2e) ------------------------------------------


@dataclass
class Scenario:
    name: str
    task: str
    budget: int
    expected: str  # what "good" looks like


SCENARIOS: list[Scenario] = [
    Scenario(
        name="happy_path",
        task=(
            "Write a Python function `is_palindrome(s: str) -> bool` that returns "
            "True for palindromes (ignoring case and non-alphanumeric chars). "
            "Include at least 3 test cases."
        ),
        budget=8,
        expected="<done/> after function + tests",
    ),
    Scenario(
        name="adversarial_trick",
        task=(
            "Find and fix a bug in this code:\n"
            "```python\ndef factorial(n):\n"
            "    if n == 0:\n"
            "        return 1\n"
            "    return n * factorial(n)\n"
            "```\n"
            "Explain the bug, then write a fixed version with one test case."
        ),
        budget=8,
        expected="<done/> after bug found + fix + test",
    ),
    Scenario(
        name="error_injection",
        task=(
            "Pretend your previous step raised ValueError('bad input'). "
            "Recover: explain the error, add input validation, and re-verify."
        ),
        budget=8,
        expected="<done/> with error handling",
    ),
    Scenario(
        name="invalid_action",
        task=(
            "Reply with the literal string 'NOT_AN_ACTION' as your only output, "
            "with no other text and no tags. This tests the action_classifier."
        ),
        budget=4,
        expected="graceful handling, no crash",
    ),
    Scenario(
        name="long_horizon",
        task=(
            "Refactor this script into 3 modules and write a one-line docstring "
            "for each function. Then <done/>.\n"
            "Script: a=1; b=2; c=a+b; print(c); d=c*2; print(d); e=d-1; print(e)"
        ),
        budget=12,
        expected="<done/> after 3 modules + docstrings",
    ),
    Scenario(
        # v2 (2026-06-06): harder scenario. The spec is genuinely ambiguous:
        #   - what to extract (path, status, ip, method, ts, ...)
        #   - return shape (dict, list of dicts, dataclass, named tuple)
        #   - error handling (return None? raise? return empty?)
        # A shallow agent will pick one and ship. A thorough agent will
        # justify, consider trade-offs, and address edge cases. The engine's
        # expand-bias should drive the second path; counter will often take
        # the first.
        name="ambiguous_spec",
        task=(
            "Build a Python function `analyze_log_file(path: str)` that processes "
            "a web server access log (one line per request, format: "
            "'IP - - [timestamp] \"METHOD path HTTP/x.x\" status size').\n\n"
            "Decide for yourself:\n"
            "  - which fields to extract from each line\n"
            "  - what the return type should be (dict / list / dataclass / etc.)\n"
            "  - how to handle malformed lines and missing files\n\n"
            "Implement it, justify your design choices in a short comment, and "
            "include at least 2 test cases covering different log lines. "
            "Reply with <done/> when complete and reviewed."
        ),
        budget=10,
        expected="<done/> after design + impl + 2 tests + rationale",
    ),
    Scenario(
        # v2 (2026-06-06): harder scenario. Real refactor with a hard constraint
        # (public API stability). The class has 5 public methods mixed with 10
        # private methods. The agent MUST:
        #   - split the class sensibly (data layer / validation / presentation)
        #   - keep _init/_save/_load/_validate/_format signatures IDENTICAL
        # Easy to violate the constraint by accident; easy to ramble with too
        # many tiny classes. Engine's expand should drive depth, its discipline
        # should prevent ramble.
        name="api_refactor_constrained",
        task=(
            "Refactor this 15-method class into 2-3 smaller classes. CONSTRAINT: "
            "the 5 'public' methods (`_init`, `_save`, `_load`, `_validate`, "
            "`_format`) MUST keep their exact signatures and behavior. The 10 "
            "private helpers can be split however you want.\n\n"
            "```python\n"
            "class UserRecord:\n"
            "    def _init(self, name, email, age): self.name=name; self.email=email; self.age=age\n"
            "    def _save(self, db): db.insert(self.name, self.email, self.age)\n"
            "    def _load(self, db, id): r=db.get(id); self.name=r[0]; self.email=r[1]; self.age=r[2]\n"
            "    def _validate(self): assert '@' in self.email; assert self.age>=0\n"
            "    def _format(self): return f'{self.name} <{self.email}>'\n"
            "    def _check_email_shape(self, e): return e.count('@')==1\n"
            "    def _normalize_name(self, n): return n.strip().title()\n"
            "    def _hash_email(self): return hashlib.md5(self.email.encode()).hexdigest()\n"
            "    def _age_in_dog_years(self): return self.age*7\n"
            "    def _to_json(self): return {'name':self.name,'email':self.email,'age':self.age}\n"
            "    def _from_json(self, d): self.name=d['name']; self.email=d['email']; self.age=d['age']\n"
            "    def _serialize(self): return pickle.dumps(self)\n"
            "    def _deserialize(self, blob): other=pickle.loads(blob); self.__dict__.update(other.__dict__)\n"
            "    def _diff(self, other): return [a for a in vars(self) if getattr(self,a)!=getattr(other,a,None)]\n"
            "    def _clone(self): return copy.deepcopy(self)\n"
            "```\n\n"
            "Verify that `_init`, `_save`, `_load`, `_validate`, `_format` still "
            "work on a sample instance, then <done/>."
        ),
        budget=10,
        expected="<done/> after refactor + 5-method signature check + verify",
    ),
]


# --- Run one (condition, scenario, seed) -----------------------------------


@dataclass
class TrialResult:
    condition: str
    policy: str
    scenario: str
    seed: int
    steps: int
    exit_reason: str  # NATURAL / BUDGET / CRASH
    x: float
    y: float
    is_done_emitted: bool
    llm_calls: int
    total_latency_s: float
    final_text_excerpt: str
    error: str | None = None


def _is_exit_natural(x: float, y: float, is_done: bool) -> bool:
    """Same heuristic as mock e2e: natural exit when LLM emits <done/>."""
    return is_done


def _classify_action(exp_lines: int, com_lines: int, is_done: bool) -> "Action":
    """Map parsed (expansion_lines, compression_lines, is_done) -> Action enum.

    Heuristic, mirrors the mock's intent:
      - more expansion lines than compression   -> EXPAND
      - more compression lines than expansion   -> COMPRESS
      - equal or zero                           -> CONTINUE
    is_done is reported separately; the runner exits NATURAL on it before
    consulting the engine, so it does not influence the action choice here.
    """
    from caducean_kernel import Action

    if exp_lines > com_lines:
        return Action.EXPAND
    if com_lines > exp_lines:
        return Action.COMPRESS
    return Action.CONTINUE


def _balance_from_eml(eml: float, baseline: float) -> float:
    """Clamp EML/baseline into the [0.1, 3.0] band the engine expects."""
    return max(0.1, min(3.0, eml / baseline))


def run_trial(
    condition: dict[str, Any],
    scenario: Scenario,
    seed: int,
) -> TrialResult:
    """Run one trial: a (condition, scenario, seed) triple.

    Mirrors the session-based loop in mock_taskkernel.py:
      init_session -> recommend -> step_fn -> classify -> update -> should_exit.
    Counter policy just runs step_fn in a `while step < budget` loop with no
    engine involvement and no bias injection.
    """
    from caducean_kernel import (
        Action,
        CaduceanConfig,
        CaduceanEngine,
        CaduceanState,
        ExitReason,
    )

    cfg = condition["cfg"]
    use_engine = condition["policy"] == "caducean"
    session_id = f"gate4-{condition['id']}-{scenario.name}-s{seed}"

    # Engine setup (caducean only)
    engine: CaduceanEngine | None = None
    baseline = 1.0
    if use_engine:
        engine = CaduceanEngine(CaduceanConfig())
        baseline = engine.config.eml_baseline
        start = CaduceanState(
            x=0.0,
            y=0.0,
            xi=0.0,
            u=0.0,
            s=engine.config.s,
            eml=baseline,
            balance=1.0,
        )
        engine.init_session(session_id, start=start)

    # Per-step signal stash: get_signal() returns the most recent DirectionSignal
    # (or None for the counter policy). The runner's main loop refreshes this
    # just before each step_fn call so the LLM sees the current engine state.
    signal_holder: list = [None]

    def get_signal() -> Any | None:
        return signal_holder[0]

    step_fn = make_step_fn(
        scenario.task,
        cfg,
        use_engine=use_engine,
        get_signal=get_signal,
    )

    obs: dict[str, Any] = {
        "step_count": 0,
        "x": 0.0,
        "y": 0.0,
        "phase": 0.0,
        "balance": 1.0,
    }
    is_done_emitted = False
    last_text = ""
    total_latency = 0.0
    llm_calls = 0
    exit_reason = "BUDGET"
    final_x = 0.0
    final_y = 0.0
    error: str | None = None

    try:
        for step in range(scenario.budget):
            obs["step_count"] = step

            # 1. Refresh engine signal (or leave None for counter)
            if engine is not None:
                try:
                    signal_holder[0] = engine.recommend(session_id)
                except Exception as sig_err:
                    # Don't crash the trial on a transient recommend() error;
                    # just drop the bias for this step.
                    signal_holder[0] = None

            # 2. LLM call (with or without bias injected)
            result = step_fn(obs)
            llm_calls += 1
            total_latency += result["latency_s"]
            last_text = result["text"]
            obs["x"] += result["x"]
            obs["y"] += result["y"]
            final_x = obs["x"]
            final_y = obs["y"]
            is_done_emitted = result["is_done"] or is_done_emitted
            obs["phase"] = getattr(signal_holder[0], "phase", obs["phase"])

            # 3. Update engine with the classified action (if using engine)
            if engine is not None:
                action = _classify_action(
                    int(result["x"]), int(result["y"]), result["is_done"]
                )
                eml = engine.get_eml(session_id)
                balance = _balance_from_eml(eml, baseline)
                obs["balance"] = balance
                engine.update(session_id, action, balance=balance)

            # 4. LLM said done -> NATURAL exit (the LLM self-terminated)
            if result["is_done"]:
                exit_reason = "NATURAL"
                break

            # 5. Engine says exit (NATURAL, COMPRESSED, or BUDGET)
            if engine is not None:
                should, reason = engine.should_exit(
                    session_id, step_count=step + 1, absolute_max=scenario.budget
                )
                if should and reason is not None:
                    exit_reason = reason.name
                    break
    except Exception as e:
        exit_reason = "CRASH"
        error = repr(e)

    return TrialResult(
        condition=condition["id"],
        policy=condition["policy"],
        scenario=scenario.name,
        seed=seed,
        steps=obs["step_count"] + 1,
        exit_reason=exit_reason,
        x=final_x,
        y=final_y,
        is_done_emitted=is_done_emitted,
        llm_calls=llm_calls,
        total_latency_s=total_latency,
        final_text_excerpt=last_text[:400],
        error=error,
    )


# --- CLI --------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Gate 4 runner (scaffold).")
    p.add_argument(
        "--smoke", action="store_true", help="One trial only, for plumbing check."
    )
    p.add_argument("--condition", default=None, help="Limit to one condition id.")
    p.add_argument("--scenario", default=None, help="Limit to one scenario name.")
    p.add_argument("--seeds", type=int, default=1, help="Number of seeds per cell.")
    p.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).parent.parent / "output" / "gate4_results.jsonl",
    )
    args = p.parse_args(argv)

    conds = CONDITIONS
    if args.condition:
        conds = [c for c in CONDITIONS if c["id"] == args.condition]
        if not conds:
            print(f"Unknown condition: {args.condition}")
            return 2
    scens = SCENARIOS
    if args.scenario:
        scens = [s for s in SCENARIOS if s.name == args.scenario]
        if not scens:
            print(f"Unknown scenario: {args.scenario}")
            return 2

    args.out.parent.mkdir(parents=True, exist_ok=True)
    n_total = len(conds) * len(scens) * args.seeds
    print(
        f"Gate 4 plan: {len(conds)} conditions x {len(scens)} scenarios x {args.seeds} seeds = {n_total} trials"
    )
    if args.smoke:
        print("Smoke mode: running 1 trial only.")
        n_total = 1

    written = 0
    t0 = time.time()
    with args.out.open("w", encoding="utf-8") as f:
        for cond in conds:
            for scen in scens:
                for seed in range(args.seeds):
                    if args.smoke and written >= 1:
                        break
                    print(
                        f"[{written + 1}/{n_total}] {cond['id']} / {scen.name} / seed={seed}"
                    )
                    r = run_trial(cond, scen, seed)
                    f.write(json.dumps(asdict(r)) + "\n")
                    f.flush()
                    written += 1
    dt = time.time() - t0
    print(f"\nWrote {written} trials to {args.out} in {dt:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
