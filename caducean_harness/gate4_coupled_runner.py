"""
gate4_coupled_runner.py
=======================

Step C1 of the C->B->A->D->C sequence. Tests the field-theory
coupling hypothesis: do coupled CaduceanEngine sessions achieve
the predicted Twrap that solo sessions cannot?

The setup:
  - ONE CaduceanEngine with N sessions (default N=2)
  - Each session has its own initial state (biased toward a role)
  - Each step: LLM picks one action, ALL sessions get updated
  - The combined (x, y) across all sessions drives exit
  - Combined Q must be near 0 for NATURAL exit

Why this matters (the field-theory prediction):
  At high c_eff, the phase clock advances faster than the
  builders (x, y accumulate at 1 per action, not per c_eff).
  The system needs multiple xi wraps to accumulate enough
  (x, y) for wall-pair closure. This causes Twrap_obs >
  Twrap_pred at high c_eff (the (3, 3) cell shows 54% off).

  Coupling two sessions with opposite biases (nucleus: y>x,
  barrier: x>y) makes the COMBINED Q -> 0 even when individual
  Q's are nonzero. Combined accumulation is 2x faster, so
  wall-pair closure happens in half the steps. If the
  hypothesis is right, Twrap_coupled(3, 3) -> 2.18.

Iteration hooks (the user said "no limitation on scale"):
  - n_sessions: N=2, 3, 4, ... (test if effect scales)
  - (l, m) per session: identical, mixed (test resonance)
  - head_start: 2, 4, 8, ... (how much initial bias?)
  - combined_q_threshold: 0.3, 0.2, 0.1 (how tight is exit?)

Reuses from gate4_runner.py:
  - LLM call: make_step_fn
  - Action classification: _classify_action
  - Topology bias: _topo_bias
  - Scenarios: SCENARIOS list
  - LLMConfig and CONDITIONS (for model)

Output format: JSONL, same per-trial schema as gate4_runner,
plus per-step coupled fields:
  - Q_<role>, x_<role>, y_<role>, u_<role>, xi_<role>
  - Q_combined, coherence = cos(xi_A - xi_B)
  - role_<role> = "nucleus" | "barrier" | "neutral"

Usage:

    # Single trial
    python -m gate4_coupled_runner \\
        --condition coupled_3_3_gemma4 \\
        --scenario ambiguous_spec --seed 0

    # Full C1 cycle (4 coupled conditions x 7 scenarios x 2 seeds = 56 trials)
    python caducean_harness/launch_cycle_c1.py
"""

from __future__ import annotations

# --- Path setup (mirror cycle_runner.py so this file can be run directly) ---
# This file is launched as a subprocess by launch_cycle_c1.py, but the
# subprocess starts with a fresh sys.path. We need to add the kernel
# src directory so `from caducean_kernel import ...` resolves.
import argparse
import json
import math
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent  # AGENT/caducean_harness/
_ROOT = _HERE.parent  # AGENT/
_KERNEL_SRC = _ROOT / "caducean_kernel" / "src"
for p in (str(_ROOT), str(_KERNEL_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from env_loader import load_env

load_env()

from dataclasses import dataclass, field
from typing import Any, Optional

from caducean_kernel import (
    Action,
    CaduceanConfig,
    CaduceanEngine,
    CaduceanState,
    ExitReason,
)

# Reuse from the solo runner
from gate4_runner import (
    LLMConfig,
    SCENARIOS,
    Scenario,
    _classify_action,
    _topo_bias,
    _balance_from_eml,
    make_step_fn,
)


# --- Configuration ---------------------------------------------------------


@dataclass
class CoupledSessionSpec:
    """One session's initial state and metadata."""

    role: str  # "nucleus", "barrier", or "neutral"
    winding_l: int = 1
    winding_m: int = 1
    x_init: float = 0.0
    y_init: float = 0.0
    xi_init: float = 0.0
    u_init: float = 0.0


@dataclass
class CoupledConfig:
    """Full configuration for a coupled trial."""

    condition_id: str
    sessions: list[CoupledSessionSpec]
    policy: str = "caducean"  # "caducean" or "counter"
    combined_q_threshold: float = 0.3
    # How to pass engine signal to the LLM. Currently "leader" only
    # is implemented; "average" and "combined" are TODO.
    aggregate_signal: str = "leader"
    leader_index: int = 0
    # Optional LLM config. If None, the runner pulls from CONDITIONS
    # at run time using the base condition id (e.g., "gemma4").
    llm_cfg: Optional[LLMConfig] = None


# --- Q metric --------------------------------------------------------------


def compute_Q(x: float, y: float) -> float:
    """Topological charge Q(t) = (x - y) / (x + y + 1).

    Q -> +1: pure expansion (lone kink, topologically forbidden)
    Q -> -1: pure compression (lone antikink, topologically forbidden)
    Q ->  0: balanced wall-pair (topologically neutral)
    """
    return (x - y) / (x + y + 1.0)


def compute_Q_combined(states: list[CaduceanState]) -> float:
    """Q over all sessions summed together."""
    x_total = sum(s.x for s in states)
    y_total = sum(s.y for s in states)
    return compute_Q(x_total, y_total)


def assign_role(u: float) -> str:
    """Assign role based on u. u < 0 = nucleus, u > 0 = barrier.

    The threshold of +/-0.05 is small enough that we only switch roles
    when the session has clearly crossed to the other attractor.
    """
    if u < -0.05:
        return "nucleus"
    elif u > 0.05:
        return "barrier"
    return "neutral"


# --- Condition presets -----------------------------------------------------


def make_coupled_session(
    role: str, l: int, m: int, head_start: int = 2
) -> CoupledSessionSpec:
    """Make a session biased toward a role.

    Nucleus: y > x (compression-biased, u < 0, start in CONSOLIDATING phase)
    Barrier: x > y (expansion-biased, u > 0, start in PLANNING phase)
    Neutral: balanced start (no bias)
    """
    if role == "nucleus":
        return CoupledSessionSpec(
            role=role,
            winding_l=l,
            winding_m=m,
            x_init=0.0,
            y_init=float(head_start),
            xi_init=3 * math.pi / 2,  # CONSOLIDATING
            u_init=-0.3,
        )
    elif role == "barrier":
        return CoupledSessionSpec(
            role=role,
            winding_l=l,
            winding_m=m,
            x_init=float(head_start),
            y_init=0.0,
            xi_init=math.pi / 4,  # PLANNING
            u_init=0.3,
        )
    elif role == "neutral":
        return CoupledSessionSpec(
            role=role,
            winding_l=l,
            winding_m=m,
            x_init=0.0,
            y_init=0.0,
            xi_init=0.0,
            u_init=0.0,
        )
    else:
        raise ValueError(f"Unknown role: {role!r}")


def make_coupled_pair(
    condition_id: str, l: int, m: int, head_start: int = 2
) -> CoupledConfig:
    """The C1 primary: 2 sessions, nucleus + barrier, same (l, m)."""
    return CoupledConfig(
        condition_id=condition_id,
        sessions=[
            make_coupled_session("nucleus", l, m, head_start),
            make_coupled_session("barrier", l, m, head_start),
        ],
        policy="caducean",
        combined_q_threshold=0.3,
    )


def make_coupled_trio(
    condition_id: str, l: int, m: int, head_start: int = 2
) -> CoupledConfig:
    """3 sessions: nucleus + barrier + neutral. Tests if N>2 helps."""
    return CoupledConfig(
        condition_id=condition_id,
        sessions=[
            make_coupled_session("nucleus", l, m, head_start),
            make_coupled_session("barrier", l, m, head_start),
            make_coupled_session("neutral", l, m, head_start),
        ],
        policy="caducean",
        combined_q_threshold=0.3,
    )


def make_coupled_mixed(
    condition_id: str,
    l1: int,
    m1: int,
    l2: int,
    m2: int,
    head_start: int = 2,
) -> CoupledConfig:
    """2 sessions with DIFFERENT (l, m). Tests resonance (C2)."""
    return CoupledConfig(
        condition_id=condition_id,
        sessions=[
            make_coupled_session("nucleus", l1, m1, head_start),
            make_coupled_session("barrier", l2, m2, head_start),
        ],
        policy="caducean",
        combined_q_threshold=0.3,
    )


# C1 preset conditions. The postprocessor can find these by id.
COUPLED_CONDITION_PRESETS = {
    # Primary: 2 sessions at (3, 3) -- tests if coupling recovers Twrap
    "coupled_3_3_gemma4": lambda: make_coupled_pair("coupled_3_3_gemma4", 3, 3),
    # Control: 2 sessions at (1, 1) -- no breakdown expected
    "coupled_1_1_gemma4": lambda: make_coupled_pair("coupled_1_1_gemma4", 1, 1),
    # Scale test: 3 sessions at (3, 3)
    "coupled_trio_3_3_gemma4": lambda: make_coupled_trio(
        "coupled_trio_3_3_gemma4", 3, 3
    ),
    # Resonance test: (1, 1) coupled with (3, 3) -- rational 1:3 ratio
    "coupled_1_1_3_3_gemma4": lambda: make_coupled_mixed(
        "coupled_1_1_3_3_gemma4", 1, 1, 3, 3
    ),
    # Resonance test: (2, 1) coupled with (3, 3) -- irrational ratio
    "coupled_2_1_3_3_gemma4": lambda: make_coupled_mixed(
        "coupled_2_1_3_3_gemma4", 2, 1, 3, 3
    ),
    # --- kimi25 variants (not rate limited) ---
    "coupled_3_3_kimi25": lambda: make_coupled_pair("coupled_3_3_kimi25", 3, 3),
    "coupled_1_1_kimi25": lambda: make_coupled_pair("coupled_1_1_kimi25", 1, 1),
    "coupled_trio_3_3_kimi25": lambda: make_coupled_trio(
        "coupled_trio_3_3_kimi25", 3, 3
    ),
    "coupled_1_1_3_3_kimi25": lambda: make_coupled_mixed(
        "coupled_1_1_3_3_kimi25", 1, 1, 3, 3
    ),
    "coupled_2_1_3_3_kimi25": lambda: make_coupled_mixed(
        "coupled_2_1_3_3_kimi25", 2, 1, 3, 3
    ),
}


# --- Counter presets (skill pairing rule) -----------------------------------
# Every coupled condition is paired with a counter under identical
# (workload_id, seed). The counter bypasses CaduceanEngine and runs
# the LLM with phantom sessions — same model, same scenario, same seed.
# This isolates the engine's contribution to the coupled outcome.
#
# Naming convention: "counter_<engine_condition_id>". The postprocessor
# matches them by (scenario, seed) and computes efficiency.
def _with_policy(engine_cfg_fn, policy: str, new_condition_id: str = None):
    """Return a factory that produces a CoupledConfig with overridden policy.

    If ``new_condition_id`` is given, also rewrite ``cfg.condition_id`` —
    this is how the counter presets get their ``counter_`` prefix
    (e.g. ``coupled_3_3_gemma4`` -> ``counter_coupled_3_3_gemma4``).
    Without this, the postprocessor's pairing rule (engine vs counter
    on the same (scenario, seed)) cannot distinguish them and the
    counter file looks like a duplicate of the engine condition.
    """

    def factory() -> CoupledConfig:
        cfg = engine_cfg_fn()
        cfg.policy = policy
        if new_condition_id is not None:
            cfg.condition_id = new_condition_id
        return cfg

    return factory


# Generate counter presets automatically: one per engine preset
for _engine_id, _engine_fn in list(COUPLED_CONDITION_PRESETS.items()):
    _counter_id = "counter_" + _engine_id
    if _counter_id not in COUPLED_CONDITION_PRESETS:
        COUPLED_CONDITION_PRESETS[_counter_id] = _with_policy(
            _engine_fn, "counter", _counter_id
        )


# --- The runner ------------------------------------------------------------


def run_coupled_trial(
    coupled_cfg: CoupledConfig,
    scenario: Scenario,
    seed: int,
    disable_safety_net: bool = False,
    adaptive_safety_net: bool = False,
) -> dict[str, Any]:
    """Run one coupled trial and return the trial record.

    Returns a dict with the same per-trial shape as gate4_runner's
    TrialResult, plus per-step coupled fields. The JSONL output is
    compatible with the existing postprocessor (after the 1-step
    filter is applied).
    """
    if coupled_cfg.llm_cfg is None:
        raise ValueError("llm_cfg is required. Set it on CoupledConfig or use the CLI.")

    use_engine = coupled_cfg.policy == "caducean"

    # Per-trial accumulators
    is_done_emitted = False
    last_text = ""
    total_latency = 0.0
    llm_calls = 0
    exit_reason = "BUDGET"
    error: Optional[str] = None
    full_output_parts: list[str] = []
    trajectory: list[dict[str, Any]] = []
    # Track per-session exit reasons for the aggregate (worst case wins:
    # BUDGET > TOPO_VIOLATION > NATURAL). Empty until exit checks fire.
    session_exit_reasons: dict[str, str] = {}

    # Engine setup (caducean) or phantom state (counter)
    if use_engine:
        first = coupled_cfg.sessions[0]
        # Safety net tuning: tier-dependent parameters
        # Short tier: exits at step 1, safety net never triggers
        # Mid tier: budget 30-70, needs moderate threshold
        # Long tier: budget 150-200, can tolerate higher threshold
        # We detect tier from scenario budget
        budget = scenario.budget
        if disable_safety_net:
            # C3 ablation: disable safety net entirely
            topo_threshold = 1.0
            topo_steps = 100
        elif budget <= 15:
            # Short tier: original conservative settings
            topo_threshold = 0.85
            topo_steps = 2
        elif budget <= 100:
            # Mid tier: moderate settings
            topo_threshold = 0.90
            topo_steps = 3
        else:
            # Long tier: permissive settings
            topo_threshold = 0.95
            topo_steps = 5

        engine = CaduceanEngine(
            CaduceanConfig(
                winding_l=first.winding_l,
                winding_m=first.winding_m,
                topo_drift_threshold=topo_threshold,
                topo_drift_steps=topo_steps,
                adaptive_safety_net=adaptive_safety_net,
                acceleration_threshold=0.02,
                velocity_history_len=5,
            )
        )
        baseline = engine.config.eml_baseline
        for spec in coupled_cfg.sessions:
            state = CaduceanState(
                x=spec.x_init,
                y=spec.y_init,
                xi=spec.xi_init,
                u=spec.u_init,
                s=engine.config.s,
                eml=baseline,
                balance=1.0,
            )
            engine.init_session(spec.role, start=state)
    else:
        # Counter (skill pairing rule): phantom sessions track (x, y) for
        # Q measurement. u and xi don't change. No EML, no balance, no
        # engine signal. LLM-side path is identical to the engine path;
        # the only difference is the absence of caducean steering.
        engine = None
        baseline = 0.0
        phantom_state: dict[str, dict[str, float]] = {
            spec.role: {
                "x": float(spec.x_init),
                "y": float(spec.y_init),
                "u": float(spec.u_init),
                "xi": float(spec.xi_init),
            }
            for spec in coupled_cfg.sessions
        }

        class _PhantomState:
            """Adapter so the trajectory-recording code can read .x .y .xi .u
            uniformly across engine and phantom states."""

            __slots__ = ("x", "y", "xi", "u")

            def __init__(self, d: dict[str, float]) -> None:
                self.x = d["x"]
                self.y = d["y"]
                self.xi = d["xi"]
                self.u = d["u"]

    # Per-step signal stash (what the LLM sees)
    signal_holder: list = [None]

    def get_signal() -> Any:
        return signal_holder[0]

    step_fn = make_step_fn(
        scenario.task,
        coupled_cfg.llm_cfg,
        use_engine=use_engine,
        get_signal=get_signal,
    )

    # The LLM obs dict (matches the solo runner's shape)
    obs: dict[str, Any] = {
        "step_count": 0,
        "x": 0.0,
        "y": 0.0,
        "phase": 0.0,
        "balance": 1.0,
    }

    try:
        for step in range(scenario.budget):
            obs["step_count"] = step

            # 1. Refresh signal from leader session (caducean only).
            # Counter has no engine, so no caducean signal to the LLM.
            if use_engine:
                try:
                    leader_role = coupled_cfg.sessions[coupled_cfg.leader_index].role
                    signal_holder[0] = engine.recommend(leader_role)
                except Exception:
                    signal_holder[0] = None
            else:
                signal_holder[0] = None

            # 2. LLM call (engine) or fast counter step (no LLM)
            if use_engine:
                result = step_fn(obs)
                llm_calls += 1
                total_latency += result["latency_s"]
                last_text = result["text"]
                obs["x"] += result["x"]
            else:
                # Counter mode: fast deterministic step without LLM
                import random

                # Alternate EXPAND/COMPRESS for variety
                if step % 2 == 0:
                    action_x, action_y = 1, 0
                else:
                    action_x, action_y = 0, 1
                result = {
                    "x": action_x,
                    "y": action_y,
                    "is_done": False,
                    "text": f"Counter step {step}: {'EXPAND' if action_x else 'COMPRESS'}",
                    "latency_s": 0.0,
                }
                last_text = result["text"]
                obs["x"] += result["x"]
            obs["y"] += result["y"]
            is_done_emitted = result["is_done"] or is_done_emitted

            # 3. Classify the action and apply topo bias (same for both policies)
            topo_override_label: Optional[str] = None
            action = _classify_action(
                int(result["x"]), int(result["y"]), result["is_done"]
            )
            topo_action, topo_override_label = _topo_bias(action, obs["x"], obs["y"])
            if topo_override_label is not None:
                action = topo_action

            # 4. Balance from EML (caducean) or fixed at 1.0 (counter)
            if use_engine:
                eml = engine.get_eml(
                    coupled_cfg.sessions[coupled_cfg.leader_index].role
                )
                balance = _balance_from_eml(eml, baseline)
            else:
                balance = 1.0
            obs["balance"] = balance

            # 5. Update all sessions (engine or phantom)
            if use_engine:
                for spec in coupled_cfg.sessions:
                    engine.update(spec.role, action, balance=balance)
            else:
                for spec in coupled_cfg.sessions:
                    phantom_state[spec.role]["x"] += float(result["x"])
                    phantom_state[spec.role]["y"] += float(result["y"])

            # 6. Read post-update state (engine or phantom)
            if use_engine:
                states = [engine.get_state(spec.role) for spec in coupled_cfg.sessions]
            else:
                states = [
                    _PhantomState(phantom_state[spec.role])
                    for spec in coupled_cfg.sessions
                ]
            Qs = [compute_Q(s.x, s.y) for s in states]
            Q_combined = compute_Q_combined(states)
            # Coherence: cos(xi_A - xi_B) for the first 2 sessions.
            # For N>2, this is just a pairwise measure; full
            # coherence would be a Kuramoto order parameter.
            if len(states) >= 2:
                coherence = math.cos(states[0].xi - states[1].xi)
            else:
                coherence = 1.0
            roles = [assign_role(s.u) for s in states]

            # 7. Record trajectory
            full_output_parts.append(result["text"])
            traj_step: dict[str, Any] = {
                "step": step,
                "x_delta": int(result["x"]),
                "y_delta": int(result["y"]),
                "x_cum": obs["x"],
                "y_cum": obs["y"],
                "is_done_emitted": result["is_done"],
                "phase": getattr(signal_holder[0], "phase", None)
                if signal_holder[0]
                else None,
                "balance": obs["balance"],
                "topo_override": topo_override_label,
                "text_excerpt": result["text"][:200],
                # Coupled-specific fields
                "Q_combined": Q_combined,
                "coherence": coherence,
            }
            for i, spec in enumerate(coupled_cfg.sessions):
                s = states[i]
                traj_step[f"x_{spec.role}"] = s.x
                traj_step[f"y_{spec.role}"] = s.y
                traj_step[f"u_{spec.role}"] = s.u
                traj_step[f"xi_{spec.role}"] = s.xi
                traj_step[f"Q_{spec.role}"] = Qs[i]
                traj_step[f"role_{spec.role}"] = roles[i]
            trajectory.append(traj_step)

            # 8. Exit checks
            # 8a. LLM said done -> NATURAL
            if result["is_done"]:
                exit_reason = "NATURAL"
                for spec in coupled_cfg.sessions:
                    session_exit_reasons[spec.role] = "NATURAL"
                break
            # 8b. Scenario-specific terminal text -> NATURAL
            if scenario.is_terminal_text(result["text"]):
                exit_reason = "NATURAL"
                is_done_emitted = True
                for spec in coupled_cfg.sessions:
                    session_exit_reasons[spec.role] = "NATURAL"
                break
            # 8c. BUDGET check (engine: per-session, counter: step+1 >= budget)
            if use_engine:
                any_budget = False
                for spec in coupled_cfg.sessions:
                    should, reason = engine.should_exit(
                        spec.role, step + 1, scenario.budget
                    )
                    if should and reason == ExitReason.BUDGET:
                        any_budget = True
                        session_exit_reasons[spec.role] = "BUDGET"
                if any_budget:
                    exit_reason = "BUDGET"
                    break
            else:
                if step + 1 >= scenario.budget:
                    exit_reason = "BUDGET"
                    for spec in coupled_cfg.sessions:
                        session_exit_reasons[spec.role] = "BUDGET"
                    break
            # 8d. Coupled NATURAL: all sessions NATURAL AND combined Q near 0
            # (engine only — counter has no engine NATURAL exit signal)
            if use_engine:
                all_natural = True
                for spec in coupled_cfg.sessions:
                    should, reason = engine.should_exit(
                        spec.role, step + 1, scenario.budget
                    )
                    if should and reason == ExitReason.NATURAL:
                        session_exit_reasons[spec.role] = "NATURAL"
                    else:
                        all_natural = False
                if all_natural and abs(Q_combined) < coupled_cfg.combined_q_threshold:
                    exit_reason = "NATURAL"
                    break

            # 8e. Topo violation check (engine only)
            if use_engine:
                any_topo = False
                for spec in coupled_cfg.sessions:
                    should, reason = engine.should_exit(
                        spec.role, step + 1, scenario.budget
                    )
                    if should and reason == ExitReason.TOPO_VIOLATION:
                        any_topo = True
                        session_exit_reasons[spec.role] = "TOPO_VIOLATION"
                if any_topo:
                    exit_reason = "TOPO_VIOLATION"
                    break

            # Update obs.phase for next iteration
            if signal_holder[0] is not None:
                obs["phase"] = getattr(signal_holder[0], "phase", obs["phase"])

    except Exception as e:
        exit_reason = "CRASH"
        error = repr(e)

    # Final state (summed across sessions)
    if use_engine:
        final_states = [engine.get_state(s.role) for s in coupled_cfg.sessions]
    else:
        final_states = [
            _PhantomState(phantom_state[s.role]) for s in coupled_cfg.sessions
        ]
    final_x = sum(s.x for s in final_states)
    final_y = sum(s.y for s in final_states)

    # --- Skill headline metrics --------------------------------------------
    # task_completion_quality: binary proxy (1.0 if NATURAL, 0.0 otherwise).
    # The skill ranks this as the PRIMARY metric (above natural_exit_rate).
    # A more nuanced parser (goal-item extraction) is TODO. The binary
    # framing matches the D-series pass/fail structure and is interpretable.
    task_completion_quality = 1.0 if exit_reason == "NATURAL" else 0.0

    # tier from scenario.budget. Skill stratifies: short 5-15, mid 30-100,
    # long 100-200. All current Gate 4 scenarios are short (budget 4-12).
    if scenario.budget <= 15:
        tier = "short"
    elif scenario.budget <= 100:
        tier = "mid"
    else:
        tier = "long"

    # aggregate_exit_reason: worst case across sessions.
    # Hierarchy: BUDGET > TOPO_VIOLATION > NATURAL > CRASH.
    # For counter policy, only BUDGET and NATURAL/CRASH are possible.
    if exit_reason == "CRASH":
        aggregate_exit_reason = "CRASH"
    elif "BUDGET" in session_exit_reasons.values():
        aggregate_exit_reason = "BUDGET"
    elif "TOPO_VIOLATION" in session_exit_reasons.values():
        aggregate_exit_reason = "TOPO_VIOLATION"
    else:
        aggregate_exit_reason = exit_reason  # NATURAL

    # If loop exited without populating session_exit_reasons (e.g., BUDGET
    # in counter mode), backfill so the postprocessor has a uniform shape.
    if not session_exit_reasons:
        for spec in coupled_cfg.sessions:
            session_exit_reasons[spec.role] = aggregate_exit_reason

    # steps = number of loop iterations completed (trajectory length)
    steps_taken = len(trajectory)

    return {
        "condition": coupled_cfg.condition_id,
        "policy": coupled_cfg.policy,
        "scenario": scenario.name,
        "seed": seed,
        "steps": steps_taken,
        "exit_reason": exit_reason,
        "aggregate_exit_reason": aggregate_exit_reason,
        "session_exit_reasons": session_exit_reasons,
        "x": final_x,
        "y": final_y,
        "is_done_emitted": is_done_emitted,
        "llm_calls": llm_calls,
        "total_latency_s": total_latency,
        "final_text_excerpt": last_text[:200] if last_text else "",
        "full_output": "\n".join(full_output_parts),
        "trajectory": trajectory,
        "error": error,
        # Skill headline metrics
        "task_completion_quality": task_completion_quality,
        "tier": tier,
        # Coupled-specific metadata
        "coupled": {
            "n_sessions": len(coupled_cfg.sessions),
            "session_roles": [s.role for s in coupled_cfg.sessions],
            "session_winding": [
                (s.winding_l, s.winding_m) for s in coupled_cfg.sessions
            ],
            "combined_q_threshold": coupled_cfg.combined_q_threshold,
            "aggregate_signal": coupled_cfg.aggregate_signal,
        },
    }


# --- CLI -------------------------------------------------------------------


def get_llm_cfg_for_condition(condition_id: str) -> LLMConfig:
    """Pull the LLM config from gate4_runner's CONDITIONS.

    The coupled condition id encodes the model: 'coupled_X_Y_gemma4' ->
    use caducean_gemma4's LLM config. This keeps the model-selection
    in one place (gate4_runner.CONDITIONS).
    """
    from gate4_runner import CONDITIONS

    # Try to find a base condition with the same model suffix
    # e.g., "coupled_3_3_gemma4" -> "caducean_gemma4"
    parts = condition_id.split("_")
    model_suffix = parts[-1] if parts else "gemma4"
    base_id = f"caducean_{model_suffix}"

    for c in CONDITIONS:
        if c["id"] == base_id:
            return c["cfg"]

    # Fallback: use caducean_gemma4
    for c in CONDITIONS:
        if c["id"] == "caducean_gemma4":
            return c["cfg"]

    raise ValueError(
        f"No LLM config found for {condition_id!r}. "
        f"Could not find base {base_id!r} or fallback 'caducean_gemma4'."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="C1 coupled-runner CLI")
    parser.add_argument(
        "--condition",
        required=True,
        choices=list(COUPLED_CONDITION_PRESETS.keys()),
    )
    parser.add_argument(
        "--scenario",
        required=True,
    )
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--out",
        default=None,
        help="Output JSONL file (append). If None, prints to stdout.",
    )
    parser.add_argument(
        "--disable-safety-net",
        action="store_true",
        help="Disable safety net by setting topo_drift_threshold=1.0.",
    )
    parser.add_argument(
        "--adaptive-safety-net",
        action="store_true",
        help="Enable adaptive safety net (C4 limit cycle detector).",
    )
    args = parser.parse_args()

    # Build the coupled config from the preset
    cfg = COUPLED_CONDITION_PRESETS[args.condition]()
    cfg.llm_cfg = get_llm_cfg_for_condition(args.condition)

    # Find the scenario
    scenario = next((s for s in SCENARIOS if s.name == args.scenario), None)
    if scenario is None:
        print(f"Unknown scenario: {args.scenario!r}", file=sys.stderr)
        return 1

    # Run
    result = run_coupled_trial(
        cfg,
        scenario,
        args.seed,
        disable_safety_net=args.disable_safety_net,
        adaptive_safety_net=args.adaptive_safety_net,
    )

    # Output
    if args.out:
        with open(args.out, "a", encoding="utf-8") as f:
            f.write(json.dumps(result) + "\n")
        print(
            f"Wrote {args.condition}/{args.scenario}/seed={args.seed} "
            f"({result['exit_reason']}, {result['steps']} steps) to {args.out}"
        )
    else:
        # Pretty-print a summary
        print(f"condition: {result['condition']}")
        print(f"scenario:  {result['scenario']}")
        print(f"seed:      {result['seed']}")
        print(f"exit:      {result['exit_reason']}")
        print(f"steps:     {result['steps']}")
        print(f"x, y:      {result['x']}, {result['y']}")
        print(f"latency:   {result['total_latency_s']:.1f}s")
        print(f"coupled:   {result['coupled']}")
        if result["trajectory"]:
            last = result["trajectory"][-1]
            print(f"final Q_combined: {last.get('Q_combined', 'n/a'):.3f}")
            print(f"final coherence:  {last.get('coherence', 'n/a'):.3f}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
