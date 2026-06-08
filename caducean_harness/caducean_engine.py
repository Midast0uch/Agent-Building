"""Caducean engine: 4D state vector governed by the Duffing potential.

Implements the universal kernel interface from Ch. 9 of the analysis doc:
  init / recommend / update / should_exit / get_state / serialize / deserialize

The state vector is (x, y, xi, u):
  x   expansion accumulator     (creative / generative work)
  y   compression accumulator   (validation / consolidation work)
  xi  phase angle in [0, 2pi)   (position in cognitive cycle)
  u   attentional velocity      (current momentum / directional bias)

The Duffing restoring force F(u) = a*u - b*u^3 always pushes u toward a
stable attractor (either +1 or -1). Lyapunov stability is preserved.

ARCHITECTURAL NOTE (2026-06-06):
  The engine is BIAS-FREE. It produces a DirectionSignal (target_u,
  force_magnitude, balance) — pure physics, no domain labels. The
  mapping from direction to a domain action (e.g., "EXPAND" or
  "COMPRESS") is the caller's responsibility, in their action_classifier.
  This is what makes the math universal: the same engine can drive a
  coding agent, a voice agent, or a TTS stream with completely different
  action vocabularies.
"""

from __future__ import annotations

import math
import pickle
from dataclasses import dataclass
from enum import IntEnum
from typing import Optional

# pi is a CONSTANT — keep it module-level, don't compute it inline
TWO_PI = 2.0 * math.pi


class ExitReason(IntEnum):
    """Why the loop terminated."""

    NATURAL = (
        0  # limit cycle reached consolidation phase (xi >= 3pi/2, |u| < threshold)
    )
    COMPRESSED = 1  # y/x ratio high AND EML low (over-validated, done)
    BUDGET = 2  # safety net reached (the physics should have terminated first)
    ERROR = 3  # unrecoverable failure
    TOPO_VIOLATION = 4  # |Q(t)| > topo_drift_threshold for topo_drift_steps
    #   consecutive steps. The session drifted toward a lone-kink state
    #   (lone expansion or lone compression), which is topologically
    #   forbidden on a compact domain (field theory §8). v3.2 fix —
    #   surfaces the failure as a clean exit reason instead of letting
    #   the run run to BUDGET.


class Action(IntEnum):
    """The three action types the engine accepts from the user.

    IMPORTANT: The engine does NOT interpret these. The engine tracks
    x (count of EXPAND) and y (count of COMPRESS) as accumulators, and
    uses the F(u) signal in recommend() to suggest a direction. The
    mapping from direction to Action is the user's responsibility, in
    their action_classifier. The engine treats these as opaque labels.
    """

    EXPAND = 0  # user-chosen: "I did something generative"
    COMPRESS = 1  # user-chosen: "I did something consolidating"
    CONTINUE = 2  # user-chosen: "I did something neutral"


@dataclass(frozen=True)
class DirectionSignal:
    """What the physics says: where u should go next.

    This is the engine's recommendation, in domain-agnostic form.
    The caller (kernel + action_classifier) decides what action this
    means in their domain. The engine itself is BIAS-FREE — it does
    not pre-map direction to "EXPAND" or "COMPRESS".

    Fields:
      target_u:         Which attractor the physics is pushing toward.
                        +1.0 (EXPAND-side attractor) or -1.0 (COMPRESS-side).
                        The "label" EXPAND/COMPRESS is added by the caller
                        if they need it; the physics doesn't care.
      force_magnitude:  |F(u)| = |a*u - b*u^3|. How strongly the physics
                        is pushing. 0 = equilibrium, max ~0.77 at u=+/-0.577.
      u_current:        Current u. Caller can compute |u| as a confidence
                        measure (how far from the unstable equilibrium at 0).
      phase:            Current xi. Caller can map to PLANNING/EXECUTING/
                        REVIEWING/CONSOLIDATING if useful.
      balance:          EML-derived urgency in [0.1, 3.0]. > 1.0 means
                        "system is imbalanced, phase should advance faster".
                        The physics uses this; the caller may also use it
                        to modulate step rate in their domain.
    """

    target_u: float
    force_magnitude: float
    u_current: float
    phase: float
    balance: float

    @property
    def confidence(self) -> float:
        """How far from equilibrium: 0 at u=0, ~1.0 at u=+/-1."""
        return min(1.0, abs(self.u_current))

    @property
    def is_neutral(self) -> bool:
        """True if the physics has no strong preference right now."""
        return self.force_magnitude < 0.05


@dataclass(frozen=True)
class CaduceanConfig:
    """Engine parameters. Frozen — set once at construction.

    Defaults are analytically chosen (Ch. 2 of the analysis doc).
    """

    # ── Duffing potential parameters ──────────────────────────────────
    a: float = 2.0  # well depth
    b: float = 2.0  # well width

    # ── Walk speed (primary learnable parameter, Ch. 2.4) ─────────────
    s: float = 0.32  # base; bounded [0.1, 1.0] (validated in __post_init__)

    # ── Recommendation zones ──────────────────────────────────────────
    neutral_threshold: float = 0.20  # |u| below this = near equilibrium
    force_threshold: float = 0.05  # |F(u)| below this = neutral band

    # ── Action vocabulary (kept for compatibility with old callers) ──
    # In the bias-free architecture, the engine does NOT return these.
    # The kernel/action_classifier owns the mapping. These constants
    # exist so that legacy code and tests that still expect an Action
    # enum can be migrated incrementally.

    # ── EML parameters ────────────────────────────────────────────────
    eml_baseline: float = 2.67  # empirically measured EML at balance
    eml_min: float = 1.5  # EML below this = over-compressed (synthetic-source default;
    # with a real topology-DB EML source this can be lowered to
    # the doc's analytical 0.5 — the synthetic source's range
    # is approximately [1.2, 3.0] in practice)
    eml_max: float = 3.0  # EML above this = over-explored

    # ── Exit thresholds ───────────────────────────────────────────────
    compress_ratio_threshold: float = 2.0  # y/x > this = COMPRESSED exit candidate
    natural_min_steps: int = 5  # minimum steps before NATURAL exit is allowed

    # ── Topology-violation thresholds (v3.2) ───────────────────────────
    topo_drift_threshold: float = 0.85  # |Q| > this counts as one drift step
    topo_drift_steps: int = 2  # ...for this many consecutive steps -> exit
    # Q = (x - y) / (x + y + 1). When |Q| > 0.85 the session is approaching
    # a lone-kink state (lone expansion or lone compression), which is
    # topologically forbidden on a compact domain per field theory §8.
    # Default threshold 0.85 means (x-y) is 85% of the way to a fully
    # unbalanced state. The 2-step requirement gives the model a chance
    # to correct course before the engine bails.

    # ── Adaptive safety net (C4) ────────────────────────────────────────
    # Track phase acceleration to distinguish limit cycles from drift.
    # If d²(phase)/dt² ≈ 0 (constant velocity) → limit cycle → suppress TOPO_VIOLATION
    # If d²(phase)/dt² ≠ 0 (accelerating) → genuine drift → allow TOPO_VIOLATION
    adaptive_safety_net: bool = True  # enable adaptive safety net (C4)
    acceleration_threshold: float = 0.02  # |d²(phase)/dt²| < this = limit cycle
    velocity_history_len: int = 5  # steps of velocity history for acceleration estimate

    # ── Duffing restoring force ──────────────────────────────────────
    duffing_gamma: float = 0.10  # strength of F(u) = a*u - b*u^3 restoring term.
    # 0.0 = no restoration (random walk on circle, current default).
    # > 0 = u is pulled toward +/- sqrt(a/b) = +/- 1 attractors.
    # 0.10 is the smallest value that produces a visible limit cycle
    # in the (u, xi) phase space without dominating the perturbation
    # term s*cos(xi) / s*sin(xi).

    # ── Winding numbers (v4.0) ──────────────────────────────────────────
    # Field theory: the helical band that wraps the carrier direction l
    # times and the local loop direction m times has effective wave speed
    #   c²_eff = c² · (l² + m²)
    # and so its phase advance rate scales as c_eff = sqrt(l²+m²) · c.
    # In the engine, the phase advance is `balance * s` per step, so
    # we scale by `c_eff_norm = sqrt(l²+m²) / sqrt(2)` (normalized so
    # that c_eff_norm(1,1) = 1.0, preserving v3 default behavior). The
    # predicted wrap time becomes Twrap = 2π / (s · c_eff_norm · balance).
    #
    # Defaults: (l,m) = (1,1) gives c_eff_norm = 1.0, identical to the
    # pre-v4.0 behavior. Setting l != 1 or m != 1 scales the phase
    # advance proportionally. Tested cells in v4.0: (1,1), (2,1), (1,2),
    # (2,2), (3,3). See docs/PLAN_v4_WINDING_NUMBERS.md.
    winding_l: int = 1  # carrier-direction winding
    winding_m: int = 1  # local-loop winding

    def __post_init__(self) -> None:
        # v1: validate s in safe range. A large s causes u to escape the
        # unit interval per step (u += s * cos(xi)), breaking the Duffing
        # attractor geometry and Lyapunov stability. The v2
        # TrajectoryController will enforce this dynamically; v1 enforces
        # it at construction. Silent clamping would mask configuration
        # errors, so we raise.
        if not (0.1 <= self.s <= 1.0):
            raise ValueError(
                f"s must be in [0.1, 1.0] for Duffing stability, got {self.s}"
            )
        # v4.0: validate winding numbers. Must be positive ints. (0, 0)
        # would be a degenerate geometry with c_eff = 0, freezing the
        # phase advance.
        if not (isinstance(self.winding_l, int) and isinstance(self.winding_m, int)):
            raise ValueError(
                f"winding_l and winding_m must be ints, got "
                f"l={self.winding_l!r} (type {type(self.winding_l).__name__}), "
                f"m={self.winding_m!r} (type {type(self.winding_m).__name__})"
            )
        if self.winding_l < 1 or self.winding_m < 1:
            raise ValueError(
                f"winding_l and winding_m must be >= 1, got "
                f"l={self.winding_l}, m={self.winding_m}"
            )


@dataclass
class CaduceanState:
    """The 4D cognitive position of the agent at one moment.

    Mutable: the engine mutates fields in place during update().
    """

    x: float = 0.0  # expansion accumulator
    y: float = 0.0  # compression accumulator
    xi: float = 0.0  # phase angle, always in [0, 2pi)
    u: float = 0.0  # attentional velocity
    s: float = 0.35  # current walk speed (mirrors CaduceanConfig.s)
    eml: float = 2.67  # last computed EML
    balance: float = 1.0  # last EML-derived balance, used in Zone 1 of recommend()
    c_eff: float = 1.0  # v4.0: effective speed from winding numbers.
    # c_eff = sqrt(winding_l^2 + winding_m^2) / sqrt(2), normalized so
    # c_eff(1,1) = 1.0 (preserves v3 default behavior). For (2,1) it's
    # sqrt(2.5) ≈ 1.58; for (3,3) it's 3.0. The phase advance per step
    # is `balance * s * c_eff` (instead of `balance * s`). This is the
    # field-theory c²_eff = c²(l²+m²) scaling.


class CaduceanEngine:
    """The Duffing-oscillator-governed loop kernel.

    Sync, in-memory, no I/O. One engine can hold many sessions (keyed by
    session_id string). Cross-session momentum is supported via the
    init_session(start=...) constructor.
    """

    def __init__(self, config: Optional[CaduceanConfig] = None) -> None:
        self.config = config or CaduceanConfig()
        # session_id -> state
        self._states: dict[str, CaduceanState] = {}
        # v3.2: per-session consecutive topology-drift counter. Increments
        # each step where |Q| > topo_drift_threshold, resets to 0 when
        # |Q| drops back. The engine exits TOPO_VIOLATION when the counter
        # reaches topo_drift_steps. This is the wall-pair-stability check:
        # a session that consistently approaches a lone-kink state cannot
        # close its wall-pair, which is topologically forbidden.
        self._topo_drift: dict[str, int] = {}
        # C4: per-session velocity history for adaptive safety net.
        # Tracks (phase, velocity) pairs to compute acceleration.
        # If acceleration ≈ 0 → limit cycle → suppress TOPO_VIOLATION.
        self._velocity_history: dict[str, list[tuple[float, float]]] = {}

    # ── session lifecycle ─────────────────────────────────────────────

    def init_session(
        self, session_id: str, start: Optional[CaduceanState] = None
    ) -> None:
        """Initialize or reset a session. If start is given, copies from it
        (cross-session momentum). Otherwise starts at (0, 0, 0, 0)."""
        # v4.0: compute c_eff from the config's winding numbers. The
        # formula is sqrt(l² + m²) / sqrt(2), normalized so that the
        # default (1,1) gives c_eff = 1.0 (preserving pre-v4.0 behavior).
        c_eff = math.sqrt(
            self.config.winding_l**2 + self.config.winding_m**2
        ) / math.sqrt(2.0)

        if start is None:
            self._states[session_id] = CaduceanState(s=self.config.s, c_eff=c_eff)
        else:
            # Copy so the new session's state can diverge from the source.
            new_state = CaduceanState(
                x=start.x,
                y=start.y,
                xi=start.xi,
                u=start.u,
                s=start.s,
                eml=start.eml,
                balance=start.balance,
                # v4.0: use the engine's current c_eff, not the source's.
                # This way, a session started from a (1,1) source by a
                # (2,1) engine gets the (2,1) c_eff.
                c_eff=c_eff,
            )
            self._states[session_id] = new_state

        # C4: Initialize velocity history for adaptive safety net
        self._velocity_history[session_id] = []

    def has_session(self, session_id: str) -> bool:
        return session_id in self._states

    def serialize(self, session_id: str) -> bytes:
        """Pickle the session state. v1 uses stdlib pickle; v2 may swap to
        a deterministic format."""
        return pickle.dumps(self._states[session_id], protocol=pickle.HIGHEST_PROTOCOL)

    def deserialize(self, session_id: str, blob: bytes) -> None:
        """Restore a session from pickle bytes."""
        self._states[session_id] = pickle.loads(blob)  # noqa: S301

    # ── core physics ──────────────────────────────────────────────────

    def duffing_force(self, u: float) -> float:
        """F(u) = a*u - b*u^3. Always directed toward nearest stable attractor."""
        return self.config.a * u - self.config.b * (u**3)

    def recommend(self, session_id: str) -> DirectionSignal:
        """Compute the direction signal: where the physics says u should go.

        The engine is BIAS-FREE. It does NOT pre-map direction to
        "EXPAND" or "COMPRESS" — that mapping is the caller's
        responsibility, in their action_classifier.

        What the physics tells us:
          - target_u:        Which attractor (+1 or -1) the force is
                             pushing toward. This is sign(u) when u is
                             non-near-zero; +1.0 by convention when u
                             is near zero (the unstable equilibrium).
          - force_magnitude: |F(u)|. Zero at u=0, u=+/-1, or when the
                             force is in its neutral band (< threshold).
          - u_current, phase, balance: passed through for the caller.

        The caller can derive any policy they want from these signals.
        For example, a TaskKernel might map target_u=+1 to "do something
        generative" (which it calls EXPAND) and target_u=-1 to "do
        something consolidating" (which it calls COMPRESS). A voice
        kernel might map target_u=+1 to "speak longer" and target_u=-1
        to "yield the turn." Same physics, different domain bindings.
        """
        state = self._states[session_id]
        F = self.duffing_force(state.u)

        # target_u: which attractor is F pointing toward?
        # sign(u) gives the right answer for any non-zero u.
        # For u exactly at 0 (unstable equilibrium), we default to +1
        # as a tiebreaker — but this is just a default; the caller
        # is free to interpret a zero signal however they want.
        if abs(state.u) < 1e-9:
            target_u = 1.0
        else:
            target_u = 1.0 if state.u > 0.0 else -1.0

        return DirectionSignal(
            target_u=target_u,
            force_magnitude=abs(F),
            u_current=state.u,
            phase=state.xi,
            balance=state.balance,
        )

    def advance_phase(self, session_id: str, balance: float) -> None:
        """Advance xi by balance * s * c_eff, wrap into [0, 2pi).

        v4.0: the phase advance rate is now scaled by `c_eff` (the
        effective speed from the (l,m) winding numbers). For the
        default (1,1) winding, c_eff = 1.0, so this is identical to
        the pre-v4.0 behavior. For (2,1) it's c_eff = sqrt(2.5) ≈
        1.58; for (3,3) it's 3.0. The wrap time scales as
        Twrap = 2π / (s · c_eff · balance).
        """
        state = self._states[session_id]
        new_xi = (state.xi + balance * state.s * state.c_eff) % TWO_PI
        state.xi = new_xi
        state.balance = balance

    def update(
        self,
        session_id: str,
        action: Action,
        balance: float,
    ) -> None:
        """Apply the action's effect to (x, y, u) and advance xi.

        The Duffing update rules (Ch. 2.4):
          EXPAND:   x += 1; u += s * cos(xi)        + Duffing restoring force
          COMPRESS: y += 1; u -= s * sin(xi)        + Duffing restoring force
          CONTINUE: x, y, u unchanged
          xi (always): (xi + balance * s) mod 2pi

        Restoring force (Ch. 2.2 + 2.6, Lyapunov stability):
          F(u) = a*u - b*u^3
          u    += gamma * F(u)        # F points TOWARD the nearest attractor
        This pulls u toward the nearest attractor at u* = +/- sqrt(a/b),
        which is the signature property of the Duffing oscillator.
        Without this term, u is a bounded random walk on the circle and
        the limit cycle is not guaranteed to exist.

        Why += and not -=?  F(u) is defined so that F > 0 in (0, 1)
        (force toward the +1 attractor) and F < 0 in (-1, 0) (force
        toward the -1 attractor). See `duffing_force` docstring and
        test_duffing_force_pushes_toward_nearest_attractor. The +
        sign makes the update move u TOWARD the attractor; the - sign
        would push u away, causing the divergence that
        test_consistent_failure_does_not_diverge was written to catch.

        Why apply only on EXPAND/COMPRESS?  test_phase_advances_even_
        under_continue asserts u is unchanged on CONTINUE. The
        restoring force is part of the per-action update, not a
        separate "always on" mechanism.
        """
        state = self._states[session_id]

        if action == Action.EXPAND:
            state.x += 1.0
            state.u += state.s * math.cos(state.xi)
        elif action == Action.COMPRESS:
            state.y += 1.0
            state.u -= state.s * math.sin(state.xi)
        # CONTINUE: no change to x, y, u

        # Duffing restoring force: F(u) = a*u - b*u^3. F is the force
        # vector toward the nearest attractor, so we ADD gamma*F to u.
        # Applied only on EXPAND/COMPRESS (per test spec).
        if action != Action.CONTINUE and self.config.duffing_gamma > 0.0:
            F = self.config.a * state.u - self.config.b * state.u**3
            state.u += self.config.duffing_gamma * F

        self.advance_phase(session_id, balance)

    def get_eml(self, session_id: str) -> float:
        """Compute the EML scalar (synthetic source in v1: derives from x, y).

        Updates state.eml as a side-effect so the cached value stays fresh.
        """
        from .eml import EMLCalculator  # local import to avoid cycle

        state = self._states[session_id]
        eml, _, _ = EMLCalculator(baseline=self.config.eml_baseline).compute(
            state.x, state.y
        )
        state.eml = eml
        return eml

    # ── accessors ─────────────────────────────────────────────────────

    def get_state(self, session_id: str) -> CaduceanState:
        return self._states[session_id]

    def get_xy(self, session_id: str) -> tuple[float, float]:
        state = self._states[session_id]
        return state.x, state.y

    def get_phase_and_velocity(self, session_id: str) -> tuple[float, float]:
        """Return (phase, phase_velocity) for the session.

        Phase velocity is the theoretical constant advance per step:
        balance * s * c_eff. For a stable limit cycle, this is constant.
        """
        state = self._states[session_id]
        phase_velocity = state.balance * state.s * state.c_eff
        return state.xi, phase_velocity

    # ── exit logic (Ch. 4.2) ──────────────────────────────────────────

    def should_exit(
        self,
        session_id: str,
        step_count: int,
        absolute_max: int,
    ) -> tuple[bool, Optional[ExitReason]]:
        """Endogenous + safety exit conditions.

        Returns (should_exit, reason). reason is None if should_exit is False.

        Order of checks (most specific / structural first):
          1. TOPO_VIOLATION  - |Q| > threshold for N consecutive steps
                               (lone-kink, topologically forbidden)
                               C4: suppressed if phase acceleration ≈ 0 (limit cycle)
          2. NATURAL         - consolidation phase complete
          3. COMPRESSED      - y/x high AND EML low (over-validated)
          4. BUDGET          - safety net
        """
        state = self._states[session_id]
        eml = self.get_eml(session_id)

        # 1. TOPO_VIOLATION (v3.2 + C4 adaptive): |Q(t)| > threshold for N consecutive
        #    steps. Updates the per-session drift counter; resets to 0
        #    when Q drops back below threshold. Q is undefined when both
        #    x and y are 0, so we guard with `x + y > 0`.
        #    C4: If adaptive safety net is enabled and phase acceleration ≈ 0
        #    (constant velocity = limit cycle), suppress TOPO_VIOLATION.
        if state.x + state.y > 0:
            q = (state.x - state.y) / (state.x + state.y + 1.0)
            if abs(q) > self.config.topo_drift_threshold:
                self._topo_drift[session_id] = self._topo_drift.get(session_id, 0) + 1
            else:
                self._topo_drift[session_id] = 0

            # C4: Adaptive safety net - check if we're in a stable limit cycle
            topo_violation_allowed = True
            if self.config.adaptive_safety_net:
                # Get phase and velocity for this session
                phase, velocity = self.get_phase_and_velocity(session_id)

                # Update velocity history on EVERY step (not just when drift threshold reached)
                if session_id not in self._velocity_history:
                    self._velocity_history[session_id] = []
                self._velocity_history[session_id].append((phase, velocity))

                # Keep only recent history
                max_len = self.config.velocity_history_len
                if len(self._velocity_history[session_id]) > max_len:
                    self._velocity_history[session_id] = self._velocity_history[
                        session_id
                    ][-max_len:]

                # Compute acceleration from velocity history
                if len(self._velocity_history[session_id]) >= 3:
                    velocities = [v for _, v in self._velocity_history[session_id]]
                    # Simple finite difference acceleration estimate
                    accel = (velocities[-1] - velocities[-2]) - (
                        velocities[-2] - velocities[-3]
                    )
                    # If acceleration ≈ 0, we're in a stable limit cycle
                    if abs(accel) < self.config.acceleration_threshold:
                        topo_violation_allowed = False  # Suppress TOPO_VIOLATION

            if (
                topo_violation_allowed
                and self._topo_drift[session_id] >= self.config.topo_drift_steps
            ):
                return True, ExitReason.TOPO_VIOLATION

        # 2. NATURAL: consolidation phase complete
        if (
            state.xi >= 3.0 * math.pi / 2.0
            and abs(state.u) < self.config.neutral_threshold
            and step_count >= self.config.natural_min_steps
        ):
            return True, ExitReason.NATURAL

        # 3. COMPRESSED: y/x high AND EML low
        if (
            state.x > 0
            and state.y / state.x > self.config.compress_ratio_threshold
            and eml < self.config.eml_min
        ):
            return True, ExitReason.COMPRESSED

        # 4. BUDGET: safety net
        if step_count >= absolute_max:
            return True, ExitReason.BUDGET

        return False, None
