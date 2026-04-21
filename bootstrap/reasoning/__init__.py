"""ReasoningEngine — loads and orchestrates reasoning modules based on active mode.

The engine pre-computes ReasoningContext once per injection point,
then passes it to modules. Modules never touch CoordinateStore directly.

When reasoning.enabled is false in behavior_primitives.json, this module
is never imported — zero impact on production behavior.
"""

__all__ = ["ReasoningEngine"]

import json
import os
import importlib
import sys

from .base import ReasoningContext, ReasoningModule


def _log(msg: str):
    """Minimal logging — writes to stderr, never crashes."""
    try:
        sys.stderr.write(f"[reasoning] {msg}\n")
    except Exception:
        pass


class ReasoningEngine:
    """Loads and orchestrates reasoning modules based on active mode.

    The engine pre-computes ReasoningContext once per injection point,
    then passes it to modules. Modules never touch CoordinateStore directly.
    """

    def __init__(self, store, mode: str = "smart"):
        self.store = store
        self.mode = mode
        self._active_mode = mode  # Can escalate from smart → smart_events
        self._de_escalation_counter = 0  # Track completed tasks for de-escalation
        self.modules: dict[str, ReasoningModule] = {}
        self._registry_path: str = ""
        self._modules_dir: str = ""
        self.modules = self._load_modules()

    # ── Module Loading ──────────────────────────────────────────────

    def _find_registry_path(self) -> str:
        """Locate the registry.json file relative to this package."""
        # Look in bootstrap/mcm_protocol/reasoning_modules/registry.json
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(base, "mcm_protocol", "reasoning_modules", "registry.json")

    def _load_registry(self) -> dict:
        """Load the module registry JSON."""
        path = self._find_registry_path()
        self._registry_path = path
        if not os.path.exists(path):
            _log(f"Registry not found: {path}")
            return {}
        with open(path, 'r') as f:
            return json.load(f)

    def _config_path(self, module_name: str) -> str:
        """Get the JSON config path for a module."""
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(base, "mcm_protocol", "reasoning_modules", f"{module_name}.json")

    def _import_module(self, module_name: str):
        """Dynamically import a reasoning module class."""
        # Module name maps to Python file: navigate_reasoning → NavigateReasoning
        # Convention: snake_case module name → PascalCase class name
        parts = module_name.split("_")
        class_name = "".join(p.capitalize() for p in parts)

        module_path = f"bootstrap.reasoning.{module_name}"
        try:
            mod = importlib.import_module(module_path)
            return getattr(mod, class_name)
        except (ImportError, AttributeError) as e:
            _log(f"Failed to import {module_path}.{class_name}: {e}")
            return None

    def _load_modules(self) -> dict[str, ReasoningModule]:
        """Load modules from registry.json based on active mode config.
        Graceful fallback: if a module fails to load, log warning and continue."""
        modules = {}
        try:
            registry = self._load_registry()
            mode_config = registry.get("modes", {}).get(self._active_mode, {})
            module_configs = mode_config.get("modules", {})
        except Exception as e:
            _log(f"Failed to load registry, reasoning disabled: {e}")
            return modules

        for module_name, module_config in module_configs.items():
            if not module_config.get("enabled", False):
                continue
            try:
                module_cls = self._import_module(module_name)
                if module_cls is None:
                    continue
                module = module_cls()
                module.load_config(self._config_path(module_name))
                module.enabled = True
                modules[module_name] = module
            except Exception as e:
                _log(f"Failed to load module {module_name}: {e}")
                # Graceful fallback — skip this module, continue with others
                continue
        return modules

    def _reload_modules(self):
        """Reload modules based on current active mode.
        Graceful fallback: if reload fails, keep existing modules."""
        try:
            self.modules = self._load_modules()
        except Exception as e:
            _log(f"Module reload failed, keeping existing modules: {e}")

    # ── Context Building ────────────────────────────────────────────

    def _compute_topology(self) -> dict:
        """Compute topology distribution from CoordinateStore."""
        try:
            return self.store.get_topology_distribution()
        except Exception:
            return {}

    def _compute_confidence(self) -> dict:
        """Compute confidence values from CoordinateStore."""
        try:
            return self.store.get_confidence_values()
        except Exception:
            return {}

    def _build_context(self, **kwargs) -> ReasoningContext:
        """Pre-compute ReasoningContext from CoordinateStore.
        Called once per injection point, then shared across modules.
        This is the ONLY place modules' data comes from the store."""
        session_count = self.store.get_session_count()
        active_session = self.store.get_active_session()

        # Topology (shared across navigate + session)
        topo = kwargs.pop("topology", None) or self._compute_topology()
        total_files = max(sum(topo.values()), 1) if topo else 1

        # Confidence
        conf = kwargs.pop("confidence", None) or self._compute_confidence()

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

    # ── Injection Points ───────────────────────────────────────────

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

    # ── Escalation ─────────────────────────────────────────────────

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

    @property
    def active_mode(self) -> str:
        return self._active_mode