# Smart Event Reasoning — Implementation Plan

**Created:** 2026-04-20 (Session 7)
**Updated:** 2026-04-20 (Session 8 — Review fixes, open questions resolved, codebase-aligned)
**Source:** 85+ experiments (Sessions 1-6), EXPERIMENT_ANALYSIS.md, architectural review
**Goal:** Port proven reasoning patterns from experiment.py into production as modular JSON action modules

---

## Design Principles

1. **Modular JSON action modules** — Each reasoning layer is a self-contained module with its own JSON config and Python implementation. No monolithic function.
2. **Smart as default, smart_events as escalation** — Agent starts in `smart` mode (best efficiency). Escalates to `smart_events` for bug-fix/refactor/test tasks where correctness matters more than tokens.
3. **Zero-impact when disabled** — `reasoning.enabled: false` = exact current behavior. No code paths change unless enabled. This is the obfuscation guarantee: the entire reasoning system is invisible when off.
4. **Thread-aware by default** — All event/PiN surfacing marks previous session data with `[prev session]`. No stale data confusion.
5. **Prescriptive, not descriptive** — Chain data and reasoning always say "do X next", not "here's what happened". Proven to eliminate re-reads.
6. **Narrow interface contract** — Modules receive a `ReasoningContext` dataclass, not a raw `CoordinateStore`. This decouples modules from DB internals and makes testing trivial.
7. **Additive guidance rules** — Event reasoning rules are additive (not exclusive). Multiple rules can fire simultaneously for richer guidance.

---

## Architecture: Reasoning Module System

### Module Registry Pattern

Each reasoning module is a JSON config + Python class pair:

```
bootstrap/mcm_protocol/
├── behavior_primitives.json          (existing — updated)
├── reasoning_modules/
│   ├── registry.json                 (NEW — module registry)
│   ├── nbl_expansion.json            (NEW — Layer A config)
│   ├── navigate_reasoning.json       (NEW — Layer B config)
│   ├── session_reasoning.json        (NEW — Layer C config)
│   ├── task_reasoning.json           (NEW — Layer D config)
│   └── event_reasoning.json          (NEW — Layer E config)
```

```python
bootstrap/
├── reasoning/
│   ├── __init__.py                   (NEW — module loader, exports ReasoningEngine)
│   ├── base.py                       (NEW — ReasoningModule base class + ReasoningContext)
│   ├── nbl_expansion.py              (NEW — Layer A implementation)
│   ├── navigate_reasoning.py         (NEW — Layer B implementation)
│   ├── session_reasoning.py          (NEW — Layer C implementation)
│   ├── task_reasoning.py             (NEW — Layer D implementation)
│   └── event_reasoning.py            (NEW — Layer E implementation)
```

### ReasoningContext Dataclass

**Key design decision:** Modules receive a `ReasoningContext` dataclass, not a raw `CoordinateStore`. This:
- Decouples modules from DB schema changes
- Makes unit testing trivial (no mock store needed, just a dataclass)
- Allows the engine to pre-compute shared data once per injection point
- Enables caching across injection points (navigate + session can share topology data)

```python
from dataclasses import dataclass, field
from typing import Optional

@dataclass
class ReasoningContext:
    """Narrow interface between ReasoningEngine and modules.
    Populated once per injection point by the engine, then passed to modules.
    No module ever touches CoordinateStore directly."""
    # Session context (always available)
    session_count: int = 0
    current_session_id: str = ""
    
    # Topology (shared across navigate + session)
    topology: dict = field(default_factory=dict)  # {core: N, acquisition: N, ...}
    total_files: int = 0
    core_count: int = 0
    exploration_count: int = 0
    
    # Confidence (shared across navigate + session)
    confidence: dict = field(default_factory=dict)  # {system: F, domain: F, toolpath: F}
    
    # PiN context
    pin_decision_count: int = 0
    recent_pins: list = field(default_factory=list)
    
    # Warnings
    active_warnings: list = field(default_factory=list)
    
    # File-specific context (populated for navigate + event layers)
    file_path: str = ""
    file_topology: str = ""  # CORE|EXPLORATION|ACQUISITION|EVOLUTION|ORBIT|UNKNOWN
    file_history: list = field(default_factory=list)  # code_events for this file
    file_edit_count: int = 0
    file_fail_count: int = 0
    
    # Region failures (populated for navigate + event layers)
    # Failures on this file AND its pheromone-connected neighbors
    region_failures: list = field(default_factory=list)
    
    # Pheromone routes (populated for navigate layer)
    routes: list = field(default_factory=list)
    
    # Chain context (populated for session layer)
    chain_data: dict = field(default_factory=dict)
    
    # Task context (populated for task layer)
    objective: str = ""
    task_complexity: str = "simple"  # simple|complex|escalation
    
    # Mode context
    active_mode: str = "smart"  # smart|smart_events|quality|off


@dataclass
class NavigateContext(ReasoningContext):
    """Extended context for navigate reasoning."""
    pass  # All navigate-specific fields are already in ReasoningContext


@dataclass  
class SessionContext(ReasoningContext):
    """Extended context for session reasoning."""
    pass  # All session-specific fields are already in ReasoningContext
```

### Module Interface

```python
class ReasoningModule:
    """Base class for reasoning modules. Each module is a JSON config + Python class pair."""
    
    name: str                    # Module identifier (matches JSON filename)
    layer: str                   # Injection point: nbl | navigate | session | task | event
    enabled: bool                # Active/inactive (from JSON config)
    dependencies: list[str]      # Other modules this one needs
    
    def load_config(self, config_path: str) -> dict:
        """Load JSON config for this module."""
        
    def build_reasoning(self, context: ReasoningContext) -> str | None:
        """Build reasoning text for injection. Returns None if no reasoning needed.
        
        Args:
            context: ReasoningContext dataclass with all needed data pre-computed.
                     No module ever touches CoordinateStore directly.
        """
    
    def should_escalate(self, context: ReasoningContext) -> str | None:
        """Check if this module should escalate to a higher reasoning mode.
        Returns target mode name (e.g., 'smart_events') or None.
        """
```

### Module Loader

```python
# bootstrap/reasoning/__init__.py

__all__ = ["ReasoningEngine"]

class ReasoningEngine:
    """Loads and orchestrates reasoning modules based on active mode.
    
    The engine pre-computes ReasoningContext once per injection point,
    then passes it to modules. Modules never touch CoordinateStore directly.
    """
    
    def __init__(self, store: CoordinateStore, mode: str = "smart"):
        self.store = store
        self.mode = mode
        self._active_mode = mode  # Can escalate from smart → smart_events
        self._de_escalation_counter = 0  # Track completed tasks for de-escalation
        self.modules = self._load_modules()
    
    def _load_modules(self) -> dict[str, ReasoningModule]:
        """Load modules from registry.json based on active mode config.
        Graceful fallback: if a module fails to load, log warning and continue."""
        modules = {}
        try:
            registry = self._load_registry()
            mode_config = registry.get("modes", {}).get(self._active_mode, {})
            module_configs = mode_config.get("modules", {})
        except Exception as e:
            log(f"ReasoningEngine: failed to load registry, reasoning disabled: {e}")
            return modules
        
        for module_name, module_config in module_configs.items():
            if not module_config.get("enabled", False):
                continue
            try:
                module_cls = self._import_module(module_name)
                module = module_cls()
                module.load_config(self._config_path(module_name))
                module.enabled = True
                modules[module_name] = module
            except Exception as e:
                log(f"ReasoningEngine: failed to load module {module_name}: {e}")
                # Graceful fallback — skip this module, continue with others
                continue
        return modules
    
    def _build_context(self, **kwargs) -> ReasoningContext:
        """Pre-compute ReasoningContext from CoordinateStore.
        Called once per injection point, then shared across modules.
        This is the ONLY place modules' data comes from the store."""
        session_count = self.store.get_session_count()
        active_session = self.store.get_active_session()
        
        # Topology (shared across navigate + session)
        topo = kwargs.get("topology") or self._compute_topology()
        total_files = max(sum(topo.values()), 1)
        
        # Confidence
        conf = kwargs.get("confidence") or self._compute_confidence()
        
        # Warnings
        warnings = self.store.get_active_warnings(session_count)
        
        # PiN context
        all_pins = self.store.get_pins(limit=200, validate=False)
        pin_decision_count = sum(1 for p in all_pins if p.get("pin_type") == "decision")
        recent_pins = self.store.search_pins("", limit=10)
        
        context = ReasoningContext(
            session_count=session_count,
            current_session_id=active_session.get("session_id", "") if active_session else "",
            topology=topo,
            total_files=total_files,
            core_count=topo.get("core", 0),
            exploration_count=topo.get("exploration", 0),
            confidence=conf,
            pin_decision_count=pin_decision_count,
            recent_pins=recent_pins,
            active_warnings=warnings,
            active_mode=self._active_mode,
            **kwargs,
        )
        return context
    
    def inject_nbl_reasoning(self, nbl_context: dict) -> str | None:
        """Layer A: Inject reasoning into NBL expansion."""
        module = self.modules.get("nbl_expansion")
        if not module or not module.enabled:
            return None
        context = self._build_context(**nbl_context)
        return module.build_reasoning(context)
    
    def inject_navigate_reasoning(self, file_path: str) -> str | None:
        """Layer B: Inject reasoning into navigate() response."""
        module = self.modules.get("navigate_reasoning")
        if not module or not module.enabled:
            return None
        # File-specific context
        file_node = self.store.get_file_node(file_path)
        file_topology = self.store.classify_topology_primitive(file_path) if file_node else "UNKNOWN"
        file_history = self.store.get_file_history(file_path, limit=8)
        file_edit_count = sum(1 for e in file_history if e.get("event_type") == "file_edit")
        file_fail_count = sum(1 for e in file_history if e.get("outcome") == "fail")
        routes = self.store.get_pheromone_routes(from_file=file_path, limit=3)
        # Region failures: failures on this file + pheromone-connected neighbors
        region_failures = self.store.get_file_region_failures(file_path, session_limit=2, limit=5)
        
        context = self._build_context(
            file_path=file_path,
            file_topology=file_topology,
            file_history=file_history,
            file_edit_count=file_edit_count,
            file_fail_count=file_fail_count,
            region_failures=region_failures,
            routes=routes,
        )
        return module.build_reasoning(context)
    
    def inject_session_reasoning(self) -> str | None:
        """Layer C: Inject reasoning into get_session() response."""
        module = self.modules.get("session_reasoning")
        if not module or not module.enabled:
            return None
        # Chain context
        chain_data = {}
        try:
            recent_threads = self.store.get_recent_threads(limit=1)
            if recent_threads:
                thread_id = recent_threads[0]
                chain_entries = self.store.chain_walk(thread_id, limit=5)
                active_write = self.store.chain_get_active_write(thread_id)
                chain_data = {
                    "thread_id": thread_id,
                    "recent_entries": chain_entries[:5],
                    "active_write": active_write,
                }
        except Exception:
            pass
        
        context = self._build_context(chain_data=chain_data)
        return module.build_reasoning(context)
    
    def inject_task_reasoning(self, objective: str) -> str | None:
        """Layer D: Detect task complexity and provide guidance."""
        module = self.modules.get("task_reasoning")
        if not module or not module.enabled:
            return None
        context = self._build_context(objective=objective)
        return module.build_reasoning(context)
    
    def inject_event_reasoning(self, file_path: str) -> str | None:
        """Layer E: Inject coordinate event trail for bug-fix/refactor."""
        module = self.modules.get("event_reasoning")
        if not module or not module.enabled:
            return None
        file_history = self.store.get_file_history(file_path, limit=8)
        file_node = self.store.get_file_node(file_path)
        file_topology = self.store.classify_topology_primitive(file_path) if file_node else "UNKNOWN"
        file_edit_count = sum(1 for e in file_history if e.get("event_type") == "file_edit")
        file_fail_count = sum(1 for e in file_history if e.get("outcome") == "fail")
        # Region failures: failures on this file + pheromone-connected neighbors
        region_failures = self.store.get_file_region_failures(file_path, session_limit=2, limit=5)
        
        context = self._build_context(
            file_path=file_path,
            file_topology=file_topology,
            file_history=file_history,
            file_edit_count=file_edit_count,
            file_fail_count=file_fail_count,
            region_failures=region_failures,
        )
        return module.build_reasoning(context)
    
    def check_escalation(self, context: ReasoningContext) -> bool:
        """Check if current mode should escalate (smart → smart_events).
        Triggers on: bug-fix keywords, refactor patterns, test failures in chain.
        """
        if self._active_mode != "smart":
            return False
        
        # Check task reasoning escalation
        task_module = self.modules.get("task_reasoning")
        if task_module:
            target = task_module.should_escalate(context)
            if target == "smart_events":
                self._active_mode = "smart_events"
                self._reload_modules()
                return True
        
        # Check navigate reasoning escalation
        nav_module = self.modules.get("navigate_reasoning")
        if nav_module:
            target = nav_module.should_escalate(context)
            if target == "smart_events":
                self._active_mode = "smart_events"
                self._reload_modules()
                return True
        
        return False
    
    def check_de_escalation(self) -> bool:
        """Check if smart_events should de-escalate back to smart.
        
        De-escalation happens when recent chain entries show completed tasks
        with no failures — the bug-fix/refactor task is done, so we can
        return to efficient smart mode.
        
        One-way escalation per task, but de-escalation between tasks.
        """
        if self._active_mode != "smart_events":
            return False
        
        try:
            recent_threads = self.store.get_recent_threads(limit=1)
            if not recent_threads:
                return False
            thread_id = recent_threads[0]
            chain_entries = self.store.chain_walk(thread_id, limit=3)
            
            # If last 3 chain entries are all completed with no failures,
            # the current task is done — safe to de-escalate
            if (len(chain_entries) >= 2 and
                all(e.get("result") == "completed" for e in chain_entries)):
                self._active_mode = "smart"
                self._reload_modules()
                return True
        except Exception:
            pass
        
        return False
    
    def _reload_modules(self):
        """Reload modules based on current active mode.
        Graceful fallback: if reload fails, keep existing modules."""
        try:
            self.modules = self._load_modules()
        except Exception as e:
            log(f"ReasoningEngine: module reload failed, keeping existing modules: {e}")
    
    @property
    def active_mode(self) -> str:
        return self._active_mode
```

---

## Module Specifications

### Layer A: NBL Expansion (`nbl_expansion.json` + `nbl_expansion.py`)

**Purpose:** Add reasoning flags to NBL vector so the MCP server can decode them into prescriptive rules.

**Config:**
```json
{
  "name": "nbl_expansion",
  "layer": "nbl",
  "enabled": true,
  "encoding": {
    "edit_trust": {"scale": 1000, "source": "max(core_count, exploration_count) / total_files"},
    "explore_guidance": {"scale": 1000, "source": "1.0 - (exploration_count / total_files)"},
    "confidence_level": {"scale": 1000, "source": "system_confidence"}
  },
  "mode_overrides": {
    "smart": {"enabled": true},
    "smart_events": {"enabled": true},
    "off": {"enabled": false}
  }
}
```

**Implementation:** Already exists in session_start.py `generate_nbl()`. Just needs to be wired to the module system instead of the `--reasoning` flag. The 3-value reasoning vector (edit_trust, explore_guidance, confidence_level) is already computed and added to NBL when `include_reasoning=True`.

**Changes needed:**
- `session_start.py`: Replace `--reasoning` flag check with `ReasoningEngine.inject_nbl_reasoning()` call
- No new logic — just routing through the module system

---

### Layer B: Navigate Reasoning (`navigate_reasoning.json` + `navigate_reasoning.py`)

**Purpose:** Add prescriptive guidance to navigate() responses based on file topology, PiN density, and pheromone routes.

**Config:**
```json
{
  "name": "navigate_reasoning",
  "layer": "navigate",
  "enabled": true,
  "dual_mode": {
    "simple": {
      "style": "minimal",
      "decision_surfacing": false,
      "completion_gate": true,
      "completion_gate_strength": "strong"
    },
    "complex": {
      "style": "coherent_guidance",
      "decision_surfacing": true,
      "completion_gate": true,
      "completion_gate_strength": "moderate"
    }
  },
  "escalation_triggers": {
    "to_smart_events": [
      "fail_count > 0 in file history (current session only)",
      "EVOLUTION topology (confidence falling)",
      "active gradient warnings present"
    ],
    "phase6_enhancement": "get_file_region_failures() will add pheromone-neighbor failure detection"
  },
  "rules_by_topology": {
    "CORE": "You have edited this file multiple times. Trust your knowledge — proceed with edit without re-reading.",
    "EXPLORATION": "You've touched this file before. Trust your edits — proceed with edit.",
    "ACQUISITION": "You're learning this file. Read once carefully, then edit.",
    "EVOLUTION": "⚠️ This file is being refactored (confidence falling). Be careful — verify changes thoroughly.",
    "ORBIT": "This file is connected to your core files. Read carefully before editing.",
    "UNKNOWN": "First interaction with this file. Navigate first, then read once, then edit."
  },
  "rules_by_pheromone": {
    "strong_route": "IF route weight > 1.0 → strong co-edit relationship. This file is likely relevant.",
    "weak_route": "IF route weight 0.5-1.0 → moderate connection. May be relevant.",
    "no_route": "IF no routes → uncharted territory. Proceed carefully."
  },
  "gradient_warning_rule": "IF gradient_warnings present → heed them. More prominent for complex tasks.",
  "thread_aware": true,
  "anti_patterns": [
    "Re-reading CORE or EXPLORATION files. If topology says you've edited it, trust your edits.",
    "Exploring files you've already explored. If exploration > 0, don't re-explore.",
    "Ignoring gradient warnings. They mark known pitfalls from past sessions."
  ]
}
```

**Implementation (port from experiment.py:596-750):**

```python
class NavigateReasoning(ReasoningModule):
    name = "navigate_reasoning"
    layer = "navigate"
    
    def build_reasoning(self, context: ReasoningContext) -> str | None:
        mode = context.task_complexity  # simple or complex (set by task_reasoning)
        
        # Build reasoning based on mode
        if mode == "simple":
            return self._build_simple(context)
        else:
            return self._build_complex(context)
    
    def _build_simple(self, context: ReasoningContext) -> str | None:
        """Minimal guidance for simple tasks. Just topology + completion gate."""
        parts = []
        # Topology rule
        rule = self.config["rules_by_topology"].get(context.file_topology, "")
        if rule:
            parts.append(rule)
        # Completion gate (strong for simple tasks)
        parts.append("If task is complete, STOP. Do not make additional edits or verifications.")
        return "\n".join(parts) if parts else None
    
    def _build_complex(self, context: ReasoningContext) -> str | None:
        """Adaptive guidance for complex tasks. Decision-surfacing + pheromone routes."""
        parts = []
        # Topology rule
        rule = self.config["rules_by_topology"].get(context.file_topology, "")
        if rule:
            parts.append(rule)
        # Decision surfacing
        decision_pins = [p for p in context.recent_pins if p.get("pin_type") == "decision"]
        if len(decision_pins) >= 5 and self.config["dual_mode"]["complex"]["decision_surfacing"]:
            titles = [p["title"] for p in decision_pins[:3]]
            parts.append(f"Past decisions: {', '.join(titles)}. Trust this knowledge.")
        # Pheromone routes
        strong_routes = [r for r in context.routes if r.get("weight", 0) > 1.0]
        if strong_routes:
            parts.append(self.config["rules_by_pheromone"]["strong_route"])
        # Gradient warnings
        if context.active_warnings:
            parts.append(self.config["gradient_warning_rule"])
        # Completion gate (moderate for complex tasks)
        parts.append("If task is complete, record and stop. Avoid post-completion verification loops.")
        return "\n".join(parts) if parts else None
    
    def should_escalate(self, context: ReasoningContext) -> str | None:
        """Escalate to smart_events based on file-level failure signals.
        
        Four escalation triggers (in priority order):
        1. Failures on this file in current/recent session (strongest signal)
        2. Failures on pheromone-connected neighbor files (region failures)
        3. EVOLUTION topology (confidence falling = something is wrong)
        4. Active gradient warnings (known pitfalls from past sessions)
        
        Uses get_file_region_failures() from CoordinateStore — the topology-space
        equivalent of chain_region_failures. Works in file relationship space
        (pheromone graph) rather than agent behavior space (coordinate vectors).
        """
        # Primary: failures on this file (current session only, avoid stale escalation)
        current_session = context.session_count
        current_fail_count = sum(
            1 for e in context.file_history
            if e.get("outcome") == "fail" and e.get("session_number", 0) >= current_session - 1
        )
        if current_fail_count > 0:
            return "smart_events"
        
        # Secondary: failures on pheromone-connected neighbor files
        # (co-edited files that have recently failed — the bug may be related)
        if context.region_failures:
            return "smart_events"
        
        # Tertiary: EVOLUTION topology (confidence falling = something is wrong)
        if context.file_topology == "EVOLUTION":
            return "smart_events"
        
        # Quaternary: active gradient warnings (known pitfalls)
        if context.active_warnings:
            return "smart_events"
        
        return None
```

---

### Layer C: Session Reasoning (`session_reasoning.json` + `session_reasoning.py`)

**Purpose:** Add global prescriptive guidance to get_session() responses based on system confidence, topology distribution, and decision history.

**Config:**
```json
{
  "name": "session_reasoning",
  "layer": "session",
  "enabled": true,
  "dual_mode": {
    "simple": {
      "style": "minimal",
      "history_aware": true,
      "completion_gate_strength": "strong"
    },
    "complex": {
      "style": "coherent_guidance",
      "history_aware": true,
      "completion_gate_strength": "moderate"
    }
  },
  "rules_by_confidence": {
    "high": "IF system confidence > 0.5 → proceed confidently. Trust your edits and decisions.",
    "medium": "IF system confidence 0.3-0.5 → cautious progress. Verify changes before recording.",
    "low": "IF system confidence < 0.3 → verify everything. Search PiNs for past decisions."
  },
  "rules_by_topology": {
    "core_dominant": "IF core > 50% → strong home base. Trust your knowledge.",
    "exploration_dominant": "IF exploration > 50% → still exploring. Don't re-explore.",
    "orbit_dominant": "IF orbit > 50% → many connected but unedited files. Read carefully.",
    "unknown_dominant": "IF unknown > 50% → early session. Navigate first."
  },
  "rules_by_pins": {
    "many_decisions": "IF decision pins > 10 → rich history. Search PiNs before deciding.",
    "few_decisions": "IF decision pins < 5 → limited history. Create PiNs for significant decisions.",
    "recent_warnings": "IF active warnings > 0 → heed warnings from past sessions."
  },
  "history_context": {
    "short_term_limit": 5,
    "long_term_trust_threshold": 10
  },
  "anti_patterns": [
    "Re-reading CORE or EXPLORATION files. If topology says you've edited it, trust your edits.",
    "Exploring files you've already explored. If exploration > 0, don't re-explore.",
    "Making decisions without checking past decisions. Always pin_search before deciding.",
    "Proceeding confidently when confidence is low. Low confidence means verify more.",
    "Ignoring gradient warnings. They mark known pitfalls from past sessions."
  ]
}
```

**Implementation (port from experiment.py:753-948):**

Key features to port:
- Dual-mode simple/complex selection
- Confidence-proportional guidance (high→trust, low→verify)
- Topology distribution analysis (core_pct, exploration_count)
- History-aware context: short-term (last 5 chain actions) + long-term (pin_decision_count)
- Chain context: thread_id + prior actions count
- Anti-patterns always included
- Completion gate: strong for simple, moderate for complex

---

### Layer D: Task Reasoning (`task_reasoning.json` + `task_reasoning.py`)

**Purpose:** Detect task complexity and provide task-specific guidance. This is the "smart" in smart mode — it decides simple vs complex.

**Config:**
```json
{
  "name": "task_reasoning",
  "layer": "task",
  "enabled": true,
  "complexity_detection": {
    "escalation_patterns": [
      "\\bfix\\w*\\b", "\\bbug\\w*\\b", "\\bfail\\w*\\b", "\\bdebug\\w*\\b",
      "\\bregress\\w*\\b", "\\bbroken\\b", "\\brepair\\w*\\b"
    ],
    "complex_patterns": [
      "\\brefactor\\w*\\b", "\\brestructur\\w*\\b", "\\breorganiz\\w*\\b",
      "\\brename\\b", "\\bmove\\b", "\\bextract\\b", "\\bcorrect\\w*\\b",
      "\\btest\\w*\\b"
    ],
    "simple_patterns": [
      "\\badd\\b", "\\bcreate\\b", "\\binsert\\b", "\\bnew\\b",
      "\\bdefine\\b", "\\bimplement\\b"
    ],
    "min_edit_count_for_complex": 3,
    "recency_window_sessions": 2
  },
  "mode_selection": {
    "simple": "smart",
    "complex": "smart",
    "escalation": "smart_events"
  },
  "complex_task_guidance": {
    "style": "adaptive",
    "decision_surfacing": true,
    "gradient_warnings_prominent": true,
    "completion_gate_strength": "moderate"
  }
}
```

**Implementation:**

```python
import re

class TaskReasoning(ReasoningModule):
    name = "task_reasoning"
    layer = "task"
    
    def detect_complexity(self, objective: str, context: ReasoningContext) -> str:
        """Detect task complexity from objective text + DB state.
        Returns: 'simple' | 'complex' | 'escalation'
        
        Priority: escalation > complex > simple.
        Overlapping keywords (e.g., "fix") trigger escalation, not just complex.
        """
        obj_lower = objective.lower()
        config = self.config["complexity_detection"]
        
        # Check escalation patterns first (highest priority)
        # Uses regex patterns for stemming: fix, fixing, fixed, fixes all match \bfix\w*\b
        for pattern in config["escalation_patterns"]:
            if re.search(pattern, obj_lower):
                return "escalation"
        
        # Check complex patterns
        for pattern in config["complex_patterns"]:
            if re.search(pattern, obj_lower):
                return "complex"
        
        # Check DB state: many edits on target file → complex
        # Uses edit count from context (pre-computed by engine)
        if context.file_edit_count >= config.get("min_edit_count_for_complex", 3):
            return "complex"
        
        # Check for active gradient warnings on target file
        if context.active_warnings:
            return "complex"
        
        # Default: simple
        return "simple"
    
    def get_mode_for_complexity(self, complexity: str) -> str:
        """Map complexity to reasoning mode."""
        return self.config["mode_selection"].get(complexity, "smart")
    
    def build_reasoning(self, context: ReasoningContext) -> str | None:
        """Build task-specific guidance based on detected complexity."""
        if not context.objective:
            return None
        
        complexity = self.detect_complexity(context.objective, context)
        context.task_complexity = complexity  # Set for other modules to use
        
        if complexity == "simple":
            return None  # No extra guidance needed for simple tasks
        
        # Complex or escalation: provide guidance
        guidance_config = self.config["complex_task_guidance"]
        parts = [f"Task complexity: {complexity}"]
        
        if guidance_config.get("decision_surfacing") and context.pin_decision_count >= 5:
            parts.append(f"Decision history: {context.pin_decision_count} past decisions. Search PiNs before deciding.")
        
        if guidance_config.get("gradient_warnings_prominent") and context.active_warnings:
            parts.append(f"⚠️ {len(context.active_warnings)} active warnings. Heed them — they mark known pitfalls.")
        
        gate = guidance_config.get("completion_gate_strength", "moderate")
        if gate == "strong":
            parts.append("If task is complete, STOP. No additional edits.")
        else:
            parts.append("If task is complete, record and stop. Avoid post-completion verification loops.")
        
        return "\n".join(parts)
    
    def should_escalate(self, context: ReasoningContext) -> str | None:
        """Check if task complexity warrants escalation to smart_events."""
        if not context.objective:
            return None
        complexity = self.detect_complexity(context.objective, context)
        if complexity == "escalation":
            return "smart_events"
        return None
```

---

### Layer E: Event Reasoning (`event_reasoning.json` + `event_reasoning.py`)

**Purpose:** Surface the actual decision trail from code_events for a file. This is the "smart_events" layer — it shows the agent what happened before so it can avoid repeating mistakes.

**Config:**
```json
{
  "name": "event_reasoning",
  "layer": "event",
  "enabled": false,
  "description": "Surfaces coordinate event trail for bug-fix/refactor tasks. Activated by escalation from smart mode.",
  "activation_triggers": [
    "task_reasoning detects escalation keywords",
    "navigate_reasoning detects fail_count > 0 (current session only)",
    "chain_region_failures near target file"
  ],
  "event_limit": 8,
  "thread_aware": true,
  "guidance_rules": {
    "fail_count_gt_0": "⚠️ Past failures detected on this file. Review the failure details before editing.",
    "edit_count_gte_3_and_test_gte_1": "You have extensive edit+test history on this file. Trust your knowledge — read once, edit, verify.",
    "edit_count_gte_2": "You've edited this file before. Read once, then edit. Don't re-read after editing.",
    "stale_context_warning": "Events from [previous session] may not reflect current file state. Verify with run_command before trusting."
  },
  "action_verbs": {
    "file_edit": "edited",
    "file_create": "created",
    "test_run": "tested",
    "note": "noted",
    "git_commit": "committed"
  },
  "outcome_labels": {
    "pass": "✅",
    "fail": "❌",
    "partial": "⚠️"
  }
}
```

**Implementation (port from experiment.py:501-593):**

```python
class EventReasoning(ReasoningModule):
    name = "event_reasoning"
    layer = "event"
    dependencies = ["navigate_reasoning", "task_reasoning"]
    
    def build_reasoning(self, context: ReasoningContext) -> str | None:
        if not context.file_history:
            return None
        
        current_session = context.session_count
        parts = ["📂 DECISION TRAIL"]
        
        fail_count = 0
        edit_count = 0
        test_count = 0
        
        for event in context.file_history:
            action = self.config["action_verbs"].get(event.get("event_type", ""), event.get("event_type", ""))
            outcome = self.config["outcome_labels"].get(event.get("outcome", ""), "")
            
            # Thread-aware labeling: mark events from previous sessions
            # Handle session 0 edge case: if current_session is 0, no events can be from a "previous" session
            session_label = ""
            event_session = event.get("session_number", 0)
            if current_session > 0 and event_session < current_session:
                session_label = " [previous session]"
            
            detail = event.get("description", "")
            parts.append(f"  - {action} {detail} {outcome}{session_label}")
            
            if event.get("outcome") == "fail":
                fail_count += 1
            if event.get("event_type") == "file_edit":
                edit_count += 1
            if event.get("event_type") == "test_run":
                test_count += 1
        
        # Guidance rules are ADDITIVE (not exclusive elif chain)
        # Multiple rules can fire simultaneously for richer guidance
        rules = self.config["guidance_rules"]
        if fail_count > 0:
            parts.append(rules["fail_count_gt_0"])
        # Note: edit_count_gte_3_and_test_gte_1 fires even WITH failures
        # because deep edit history is useful context regardless of failures
        if edit_count >= 3 and test_count >= 1:
            parts.append(rules["edit_count_gte_3_and_test_gte_1"])
        elif edit_count >= 2:
            parts.append(rules["edit_count_gte_2"])
        
        # Stale context warning
        has_prev_session = any(
            e.get("session_number", 0) < current_session 
            for e in context.file_history
        ) and current_session > 0  # Guard against session 0 edge case
        if has_prev_session:
            parts.append(rules["stale_context_warning"])
        
        return "\n".join(parts)
```

---

## Mode System: Smart + Smart Events + De-escalation

### Registry Config (`registry.json`)

```json
{
  "version": "1.0",
  "default_mode": "smart",
  "modules_path": "bootstrap/mcm_protocol/reasoning_modules/",
  "modes": {
    "off": {
      "description": "No reasoning injection. Raw data only.",
      "modules": {}
    },
    "smart": {
      "description": "Dual-mode reasoning: minimal for simple tasks, adaptive for complex. Best efficiency.",
      "modules": {
        "nbl_expansion": {"enabled": true},
        "navigate_reasoning": {"enabled": true, "dual_mode": true},
        "session_reasoning": {"enabled": true, "dual_mode": true},
        "task_reasoning": {"enabled": true},
        "event_reasoning": {"enabled": false}
      },
      "source": "Session 6: avg 11.8 turns, 44K tokens, 100% completion"
    },
    "smart_events": {
      "description": "Smart + coordinate event trail. Best correctness for bug-fix/refactor.",
      "modules": {
        "nbl_expansion": {"enabled": true},
        "navigate_reasoning": {"enabled": true, "dual_mode": true},
        "session_reasoning": {"enabled": true, "dual_mode": true},
        "task_reasoning": {"enabled": true},
        "event_reasoning": {"enabled": true}
      },
      "source": "Session 6: 100% functional correctness on bug-fix tasks"
    },
    "quality": {
      "description": "Smart_events + task reasoning for complex tasks. Highest quality, most tokens.",
      "modules": {
        "nbl_expansion": {"enabled": true},
        "navigate_reasoning": {"enabled": true, "dual_mode": true},
        "session_reasoning": {"enabled": true, "dual_mode": true},
        "task_reasoning": {"enabled": true, "complex_guidance": true},
        "event_reasoning": {"enabled": true}
      },
      "source": "Session 6: lowest variance (std 1.2 turns), ~9K more tokens than off"
    }
  },
  "escalation": {
    "from": "smart",
    "to": "smart_events",
    "triggers": [
      "task_reasoning detects escalation keywords (bug, fix, debug, failing)",
      "navigate_reasoning detects fail_count > 0 in file history (current session only)",
      "chain_region_failures near target file",
      "agent explicitly requests via --reasoning-mode=smart_events"
    ],
    "de_escalation": {
      "trigger": "Last 3 chain entries all completed with no failures",
      "from": "smart_events",
      "to": "smart",
      "note": "De-escalation happens between tasks, not mid-task. New session always resets to smart."
    }
  }
}
```

---

## Integration Points in session_start.py

### 1. Full Mode (get_session)

**Current flow:**
```
session_start.py --mode full → compute reasoning_data → output JSON
```

**New flow:**
```
session_start.py --mode full → 
  ReasoningEngine(store, mode=active_mode) →
    engine.check_de_escalation()  # Check if we can step down from smart_events
    engine.inject_session_reasoning() →
      session_reasoning.build_reasoning(context) →
        reasoning_text
  → output JSON with reasoning_text in "reasoning" key
```

**Changes to session_start.py:**
- Import `ReasoningEngine` from `bootstrap.reasoning`
- After computing `reasoning_data`, create engine and inject reasoning
- Add `reasoning_text` to output JSON alongside existing `reasoning` data dict
- The `reasoning` key becomes: `{"data": reasoning_data, "text": reasoning_text, "mode": engine.active_mode}`

### 2. Navigate Response (new CLI mode)

**Current:** `session_start.py --mode navigate --file X` returns file topology info.

**New:** Add reasoning injection with escalation check:
```python
# In navigate mode handler:
engine = ReasoningEngine(store, mode=active_mode)
# Check escalation BEFORE building reasoning
context = engine._build_context(file_path=args.file, ...)
escalated = engine.check_escalation(context)
# Build reasoning with potentially escalated mode
nav_reasoning = engine.inject_navigate_reasoning(file_path=args.file)
output["reasoning"] = {
    "text": nav_reasoning,
    "mode": engine.active_mode,
    "escalated": escalated
}
```

**Note:** If escalation happens, the engine reloads modules (enabling event_reasoning), so `inject_navigate_reasoning` automatically includes event trail data.

### 3. NBL Generation

**Current:** `generate_nbl()` adds 3-value reasoning vector when `include_reasoning=True`.

**New:** `ReasoningEngine.inject_nbl_reasoning()` controls whether to include the vector based on active mode config. No logic change — just routing through the module system.

### 4. Compact Mode

**Current:** No reasoning in compact mode.

**New:** Add prescriptive chain data reasoning (already proven). Compact mode gets:
- Chain data (already present)
- Escalation hint: if smart_events was active before compress, include `"reasoning_mode": "smart_events"` so recall restores the correct mode

### 5. Task Reasoning Injection Point (NEW)

**Where:** At session start, after the objective is known.

**How:** The `--objective` argument is already passed to `session_start.py`. The engine uses it to detect task complexity and set the initial mode:

```python
# In full mode handler, after creating engine:
if args.objective:
    task_context = engine._build_context(objective=args.objective)
    task_reasoning = engine.inject_task_reasoning(args.objective)
    # Check if objective triggers escalation
    engine.check_escalation(task_context)
```

This means the mode can escalate at session start based on the objective, before any file navigation happens.

---

## Implementation Phases

### Phase 1: Module Infrastructure (Day 1)

**Files to create:**
1. `bootstrap/reasoning/__init__.py` — ReasoningEngine + module loader + `__all__`
2. `bootstrap/reasoning/base.py` — ReasoningModule base class + ReasoningContext dataclass
3. `bootstrap/mcm_protocol/reasoning_modules/registry.json` — Mode registry

**Files to modify:**
1. `bootstrap/mcm_protocol/behavior_primitives.json` — Set `reasoning.enabled: true`, add `reasoning_mode: "smart"`, add `reasoning_modules_path`

**Verification:**
- `python3 -c "from bootstrap.reasoning import ReasoningEngine; print('OK')"`
- Engine loads registry, instantiates modules based on mode config
- `reasoning.enabled: false` → engine is no-op (zero impact)

### Phase 2: Core Modules + Task Reasoning (Day 2-3)

**Files to create:**
1. `bootstrap/reasoning/nbl_expansion.py` — Layer A (thin wrapper around existing logic)
2. `bootstrap/reasoning/navigate_reasoning.py` — Layer B (port from experiment.py:596-750)
3. `bootstrap/reasoning/session_reasoning.py` — Layer C (port from experiment.py:753-948)
4. `bootstrap/reasoning/task_reasoning.py` — Layer D (task complexity detection) — **moved from Phase 3**
5. `bootstrap/mcm_protocol/reasoning_modules/nbl_expansion.json`
6. `bootstrap/mcm_protocol/reasoning_modules/navigate_reasoning.json`
7. `bootstrap/mcm_protocol/reasoning_modules/session_reasoning.json`
8. `bootstrap/mcm_protocol/reasoning_modules/task_reasoning.json`

**Why Layer D is now in Phase 2:** The dual-mode simple/complex switching in Layers B and C depends on knowing the task complexity, which Layer D provides. Without it, you can't test the dual-mode behavior.

**Port strategy:**
- Extract logic from experiment.py functions into module classes
- Replace hardcoded config with JSON config references
- Add thread-aware labeling (from experiment.py, already proven)
- Add dual-mode simple/complex switching (from experiment.py smart mode)
- Add completion gate (from experiment.py, prevents post-completion spiraling)
- Use ReasoningContext dataclass instead of raw CoordinateStore

**Verification:**
- Unit test each module independently with ReasoningContext dataclass (no mock store needed)
- Compare output of `NavigateReasoning.build_reasoning()` vs `build_navigate_reasoning()` from experiment.py on same inputs
- Verify thread-aware labeling works (events from previous sessions get `[previous session]`)
- Verify session 0 edge case (no `[previous session]` labels when session_count is 0)

### Phase 3: Event Reasoning + Escalation (Day 4)

**Files to create:**
1. `bootstrap/reasoning/event_reasoning.py` — Layer E (port from experiment.py:501-593)
2. `bootstrap/mcm_protocol/reasoning_modules/event_reasoning.json`

**Escalation logic:**
```python
# In ReasoningEngine
def check_escalation(self, context: ReasoningContext) -> bool:
    """Check if smart should escalate to smart_events."""
    if self._active_mode != "smart":
        return False
    
    # Check task reasoning escalation
    task_module = self.modules.get("task_reasoning")
    if task_module:
        target = task_module.should_escalate(context)
        if target == "smart_events":
            self._active_mode = "smart_events"
            self._reload_modules()  # Enables event_reasoning
            return True
    
    # Check navigate reasoning escalation
    nav_module = self.modules.get("navigate_reasoning")
    if nav_module:
        target = nav_module.should_escalate(context)
        if target == "smart_events":
            self._active_mode = "smart_events"
            self._reload_modules()
            return True
    
    return False

def check_de_escalation(self) -> bool:
    """Check if smart_events should de-escalate back to smart.
    De-escalation happens between tasks, not mid-task."""
    if self._active_mode != "smart_events":
        return False
    
    try:
        recent_threads = self.store.get_recent_threads(limit=1)
        if not recent_threads:
            return False
        thread_id = recent_threads[0]
        chain_entries = self.store.chain_walk(thread_id, limit=3)
        
        # If last 3 chain entries are all completed with no failures,
        # the current task is done — safe to de-escalate
        if (len(chain_entries) >= 2 and
            all(e.get("result") == "completed" for e in chain_entries)):
            self._active_mode = "smart"
            self._reload_modules()
            return True
    except Exception:
        pass
    
    return False
```

**Verification:**
- Test escalation: objective contains "fix bug" → mode switches from smart to smart_events
- Test de-escalation: after 3 completed chain entries → mode switches back to smart
- Test session 0 edge case: no `[previous session]` labels when session_count is 0
- Test event_reasoning output matches experiment.py output on same inputs

### Phase 4: Production Wiring (Day 5)

**Files to modify:**
1. `bootstrap/session_start.py` — Wire ReasoningEngine into full mode, compact mode, navigate mode, and task reasoning
2. `bootstrap/mcm_protocol/behavior_primitives.json` — Final config updates

**Changes to session_start.py:**
```python
# At top
from bootstrap.reasoning import ReasoningEngine

# In full mode handler (after computing reasoning_data):
engine = ReasoningEngine(store, mode=active_mode)
# Check de-escalation first (between tasks)
engine.check_de_escalation()
# Check task-based escalation (from objective)
if args.objective:
    task_context = engine._build_context(objective=args.objective)
    engine.check_escalation(task_context)
reasoning_text = engine.inject_session_reasoning()

# In output JSON:
output["reasoning"] = {
    "data": reasoning_data,      # existing numeric data
    "text": reasoning_text,      # NEW: prescriptive guidance text
    "mode": engine.active_mode   # NEW: current reasoning mode (smart/smart_events)
}

# In navigate mode handler:
engine = ReasoningEngine(store, mode=active_mode)
# Build context and check escalation BEFORE building reasoning
nav_context = engine._build_context(file_path=args.file)
escalated = engine.check_escalation(nav_context)
# Build reasoning with potentially escalated mode (event_reasoning now enabled)
nav_reasoning = engine.inject_navigate_reasoning(file_path=args.file)
output["reasoning"] = {
    "text": nav_reasoning,
    "mode": engine.active_mode,
    "escalated": escalated
}

# In compact mode handler:
# Preserve reasoning mode for recall
output["reasoning_mode"] = engine.active_mode if engine else "smart"
```

**Verification:**
- Run `session_start.py` with `reasoning.enabled: true` → reasoning text appears in output
- Run with `reasoning.enabled: false` → exact same output as before (zero impact)
- Run navigate mode → reasoning text based on file topology
- Test escalation: navigate to file with past failures → mode switches to smart_events
- Test de-escalation: after completed tasks → mode switches back to smart

### Phase 5: Validation (Day 6)

1. **Smoke test:** Run each production task (A, I, S, T) with smart mode enabled
2. **Correctness test:** Run bug-fix task (X) with smart_events mode → expect 100% functional correctness
3. **Efficiency test:** Compare smart mode token usage vs experiment.py smart mode results
4. **Regression test:** Run with reasoning.enabled: false → verify identical behavior to current production
5. **Escalation test:** Start in smart mode, navigate to file with failures → verify escalation to smart_events
6. **De-escalation test:** After escalation, complete 3 tasks → verify de-escalation back to smart
7. **Session 0 test:** Fresh database → verify no `[previous session]` labels on events
8. **Config drift test:** Delete a JSON config file → verify graceful fallback (no crash, reasoning disabled for that module)

---

## Risk Mitigation

| Risk | Mitigation |
|------|-----------|
| Reasoning text adds too many tokens | Dual-mode: simple tasks get minimal text (1-2 lines). Only complex tasks get full guidance. |
| Stale events confuse agent | Thread-aware labeling by default. `[previous session]` suffix on all historical events. Session 0 edge case handled. |
| Post-completion spiraling | Completion gate in every module. Strong for simple tasks, moderate for complex. |
| Escalation loops (smart ↔ smart_events) | Escalation is one-way per task. De-escalation only between tasks (3 completed chain entries). New session always resets to smart. |
| Module loading fails | Graceful fallback: if module import fails, log warning, continue without reasoning. `_reload_modules()` catches exceptions and keeps existing modules. |
| Breaking existing behavior | `reasoning.enabled: false` = exact current behavior. Zero code paths change. |
| Reasoning text conflicts with system prompt | Add priority rule: reasoning text is advisory, system prompt is authoritative. Include in reasoning output: "These are suggestions based on DB state — follow system prompt if they conflict." |
| Module config drift from code | Add config validation on module load. Schema validation for each JSON config. If a config key is missing, use default from code. |
| Escalation based on stale data | Only count failures from current session (or last 2 sessions via `recency_window_sessions`). Old failures from fixed bugs don't trigger escalation. |
| ReasoningContext becomes stale mid-session | Engine rebuilds context on every injection point call. No caching across injection points that could go stale. |

---

## Zero-Impact Obfuscation Guarantee

When `reasoning.enabled: false` in `behavior_primitives.json`:

1. **ReasoningEngine is never instantiated** — `session_start.py` checks the flag before creating the engine
2. **No reasoning text in output** — The `reasoning` key in output JSON contains only the existing `reasoning_data` dict (numeric values), no `text` or `mode` keys
3. **No NBL expansion** — `generate_nbl()` behaves exactly as before, no reasoning vector appended
4. **No module imports** — The `bootstrap/reasoning/` package is never imported when disabled
5. **No DB queries added** — All new DB queries (file_history, pheromone_routes, etc.) are only called inside ReasoningEngine methods, which are never invoked
6. **No performance impact** — Zero additional DB reads, zero additional computation

This guarantee is verified by Phase 5 regression test: run with `reasoning.enabled: false` and compare output byte-for-byte with current production.

---

## Success Criteria

1. **Smart mode** matches experiment efficiency: ~11.8 avg turns, ~44K avg tokens across simple+complex tasks
2. **Smart_events mode** matches experiment correctness: 100% functional on bug-fix tasks
3. **Escalation** works: smart → smart_events when bug-fix/refactor keywords detected
4. **De-escalation** works: smart_events → smart after 3 completed chain entries
5. **Zero regression**: reasoning.enabled: false produces identical output to current production
6. **Modular**: each reasoning module can be enabled/disabled independently via JSON config
7. **Thread-aware**: all event/PiN surfacing marks previous session data correctly, including session 0 edge case
8. **Config-safe**: missing or invalid JSON config falls back gracefully, no crashes

---

## Resolved Decisions (formerly Open Questions)

### Q1: Should navigate reasoning be injected by session_start.py or the OpenCode plugin?
**Decision:** session_start.py (as recommended in the original plan). The plugin already calls session_start.py. Adding a Python dependency (reasoning modules) to the TypeScript plugin would be wrong. Keep reasoning in the Python layer.

### Q2: Should escalation state persist across compress/recall?
**Decision:** Yes. Include `reasoning_mode` in compact state. This is critical — if the agent escalated to `smart_events` mid-task, losing that on recall would cause a regression in reasoning quality. The compact mode handler already includes `reasoning_mode` in its output.

### Q3: Should task complexity detection use embeddings?
**Decision:** No, not yet. Keyword matching with regex stemming + edit count + gradient warnings is sufficient for v1. Embeddings add latency, dependency, and complexity. Revisit only if keyword matching proves insufficient in production. The regex patterns (`\bfix\w*\b`) handle stemming (fix, fixing, fixed, fixes).

### Q4: How does the OpenCode plugin know the reasoning mode?
**Decision:** session_start.py reads from behavior_primitives.json by default. The plugin doesn't need to know about reasoning modes — it just calls session_start.py and gets the output. If the user wants to override, `--reasoning-mode` CLI arg overrides the config default.

### Q5 (NEW): Should guidance rules in event_reasoning be additive or exclusive?
**Decision:** Additive. The original plan used an `elif` chain where `fail_count > 0` would suppress `edit_count_gte_3_and_test_gte_1`. This loses useful context. The fix: make all rules additive — if there are failures AND deep edit history, the agent gets both warnings. The `edit_count_gte_3_and_test_gte_1` rule fires even with failures because deep history is useful context regardless.

### Q6 (NEW): Should escalation use stale failure data from previous sessions?
**Decision:** No. Only count failures from the current session (or last `recency_window_sessions` = 2 sessions) for escalation triggers. Old failures from already-fixed bugs shouldn't trigger escalation. The `should_escalate()` method in NavigateReasoning now filters by `session_number >= current_session - 1`.

### Q7 (NEW): How to handle session 0 in thread-aware labeling?
**Decision:** Guard against session 0. If `current_session` is 0 (first session ever), no events can be from a "previous" session, so no `[previous session]` labels are applied. The condition `current_session > 0 and event_session < current_session` handles this correctly.

### Q8 (NEW): How should `should_escalate` detect failures near a file — via `chain_region_failures` or ReasoningContext?

**Problem:** The original plan called `store.chain_region_failures(["conduct"], radius=2, limit=3)` in `should_escalate`. This is wrong because:
- `chain_region_failures(coords: list)` expects **numeric coordinate vectors** (like `[0.1, 0.05]`) from the memory chain's `coords_from`/`coords_to` fields
- It works in **coordinate space** (agent behavior dimensions: domain, conduct, style, etc.)
- But escalation needs to work in **topology space** (file relationships: confidence, edge weight, z_trajectory)
- Passing `["conduct"]` (a string) as coordinates is a type mismatch

**Decision:** Implemented `get_file_region_failures()` in CoordinateStore — the topology-space equivalent. It finds failures on a file AND its pheromone-connected neighbors (co-edited files with high edge weight). This is now the 2nd escalation trigger in `should_escalate`, after direct file failures and before EVOLUTION topology.

The four escalation triggers are now:
1. **File failures** (current session): `file_fail_count > 0` — strongest signal
2. **Region failures** (pheromone neighbors): `region_failures` — catches connected file failures
3. **EVOLUTION topology**: `file_topology == "EVOLUTION"` — confidence falling
4. **Gradient warnings**: `active_warnings` present — known pitfalls