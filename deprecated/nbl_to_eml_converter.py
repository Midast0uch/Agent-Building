#!/usr/bin/env python3
"""
NBL → EML Converter — convert MCM NBL (Number Block Listing) vectors to EML trees.

The NBL is a 30-number vector encoding agent state. This module converts those
numbers into EML tree leaves, producing a tree representation of the agent's
current state that can be combined with operations.

NBL positions (simplified mapping):
  1-7:   Coordinate dimensions (capability, chrono, conduct, context, domain, style, toolpath)
  8-14:  Topology (core, acquisition, exploration, evolution, orbit)
  15-20: Landmarks + warnings
  21-30: Session metadata + chain data
"""

import json
import math
from typing import List, Optional, Dict, Any

sys_path_flag = True

# ─── Constants ───────────────────────────────────────────────────────────────

NBL_LENGTH = 30  # Number of values in NBL vector

# Coordinate dimension names (positions 1-7)
COORD_NAMES = [
    "capability", "chrono", "conduct", "context", 
    "domain", "style", "toolpath"
]

# Topology dimension names (positions 8-11)
TOPO_NAMES = ["core", "acquisition", "exploration", "evolution"]

# Session/landmark positions (positions 12-20)
SESSION_NAMES = [
    "landmarks", "warnings", "session_count",
    "unverified_edits", "active_files", "confidence",
    "total_files", "core_files", "maturity"
]

# ─── NBL Parser ──────────────────────────────────────────────────────────────

def parse_nbl(nbl_str: str) -> List[float]:
    """Parse NBL string into list of floats."""
    parts = nbl_str.strip().split()
    return [float(p) for p in parts if p.strip()]


def nbl_to_dict(nbl_str: str) -> Dict[str, float]:
    """Parse NBL string into named dict."""
    values = parse_nbl(nbl_str)
    result = {}
    all_names = COORD_NAMES + TOPO_NAMES + SESSION_NAMES
    for i, v in enumerate(values):
        if i < len(all_names):
            result[all_names[i]] = v
        else:
            result[f"pos_{i}"] = v
    return result


# ─── EML Conversion ──────────────────────────────────────────────────────────

def nbl_to_eml_leaf(nbl_str: str) -> Any:
    """Convert NBL vector to a single EML leaf node.
    
    The NBL becomes a dict leaf representing the current state.
    """
    values = parse_nbl(nbl_str)
    
    # Extract key dimensions
    coords = {}
    for i, name in enumerate(COORD_NAMES):
        if i < len(values):
            coords[name] = values[i]
    
    topology = {}
    for i, name in enumerate(TOPO_NAMES):
        idx = len(COORD_NAMES) + i
        if idx < len(values):
            topology[name] = values[idx]
    
    confidence = values[15] if len(values) > 15 else 0.0
    warnings = values[12] if len(values) > 12 else 0.0
    
    return {
        "op": "state",
        "type": "nbl",
        "coords": coords,
        "topology": topology,
        "confidence": confidence,
        "warnings": warnings,
    }


def nbl_to_eml_tree(nbl_str: str, operations: Optional[List[dict]] = None) -> list:
    """Convert NBL state into an EML tree combined with operations.
    
    Returns: ["eml", nbl_state_leaf, operations_subtree]
    """
    import sys
    sys.path.insert(0, "/mnt/c/Users/midas/AGENT")
    from eml_harness import EMLTreeBuilder, DB_STATE
    
    nbl_leaf = nbl_to_eml_leaf(nbl_str)
    
    if not operations:
        return nbl_leaf
    
    # Build operations subtree
    builder = EMLTreeBuilder()
    ops_subtree = builder.from_sequence(operations)
    
    # Combine: eml(nbl_state, operations)
    return ["eml", nbl_leaf, ops_subtree]


def state_tree(state: Dict[str, Any]) -> Any:
    """Convert a Python state dict to an EML leaf node."""
    return {
        "op": "state",
        "landmarks": len(state.get("landmarks", [])),
        "warnings": len(state.get("warnings", [])),
        "coordinates": state.get("coordinates", {}),
        "topology": state.get("topology", {}),
    }


# ─── Symbolic Regression from NBL History ────────────────────────────────────

def build_state_features(nbl_history: List[List[float]]) -> List[List[float]]:
    """Convert NBL history into feature vectors for symbolic regression.
    
    Features per time step:
    [confidence, warning_count, context_pressure, edit_trust, explore_guidance]
    """
    features = []
    for vec in nbl_history:
        if len(vec) < 16:
            vec += [0.0] * (16 - len(vec))
        feat = [
            vec[0] / 999.0,    # capability → normalized
            vec[1] / 999.0,    # chrono
            vec[2] / 999.0,    # conduct
            vec[3] / 999.0,    # context
            vec[4] / 999.0,    # domain
            vec[5] / 999.0,    # style
            vec[6] / 999.0,    # toolpath
            vec[15] / 999.0,   # confidence
            vec[16] / 999.0,   # total files
            len(vec) / 30.0,   # vector completeness
        ]
        features.append(feat)
    return features


# ─── Verification ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("NBL → EML Converter — Verification")
    print("=" * 60)
    
    # Sample NBL from session
    sample_nbl = "002 000 001 939 000 000 092 002 034 000 202 430 030 402 000 000 000 100 100 100 100 100 100 100 001 000 000 000 001 000"
    
    print(f"\n--- Sample NBL ---")
    print(f"  Input: {sample_nbl}")
    
    state_leaf = nbl_to_eml_leaf(sample_nbl)
    print(f"\n--- EML State Leaf ---")
    print(f"  {json.dumps(state_leaf, indent=2)}")
    
    # Build full state + operations tree
    ops = [
        {"op": "navigate", "file": "bootstrap/target_small.py"},
        {"op": "edit", "file": "bootstrap/target_small.py"},
    ]
    
    tree = nbl_to_eml_tree(sample_nbl, ops)
    print(f"\n--- State + Operations EML Tree ---")
    print(f"  {json.dumps(tree, indent=2)}")
    
    # Features extraction
    vec = parse_nbl(sample_nbl)
    features = build_state_features([vec])
    print(f"\n--- Extracted Features ---")
    print(f"  {features[0]}")
    
    print(f"\n{'='*60}")
    print("NBL Converter operational.")
    print(f"{'='*60}")
