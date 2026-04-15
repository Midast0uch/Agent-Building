#!/usr/bin/env python3
"""Medium-sized target module for MCM experiments.

This file is intentionally ~200 lines to test whether agents can handle
larger files without excessive re-reading or context growth.
"""

from typing import List, Dict, Optional, Tuple, Any
from dataclasses import dataclass, field
from datetime import datetime
import json
import os


# ─── Data Classes ──────────────────────────────────────────────


@dataclass
class Item:
    """A simple item with name, value, and metadata."""

    name: str
    value: float
    category: str = "default"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    tags: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "value": self.value,
            "category": self.category,
            "created_at": self.created_at,
            "tags": self.tags,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "Item":
        return cls(
            name=data["name"],
            value=data["value"],
            category=data.get("category", "default"),
            created_at=data.get("created_at", datetime.now().isoformat()),
            tags=data.get("tags", []),
        )


@dataclass
class SearchResult:
    """Result from a search operation."""

    query: str
    matches: List[Item]
    total_count: int
    search_time_ms: float = 0.0

    def to_dict(self) -> Dict:
        return {
            "query": self.query,
            "matches": [m.to_dict() for m in self.matches],
            "total_count": self.total_count,
            "search_time_ms": self.search_time_ms,
        }


# ─── Core Functions ────────────────────────────────────────────


def greet(name: str) -> str:
    """Return a greeting message."""
    return f"Hello, {name}!"


def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b


def multiply(a: int, b: int) -> int:
    """Multiply two numbers."""
    return a * b


def format_items(items: list) -> str:
    """Format a list of items as a bulleted string."""
    lines = []
    for item in items:
        lines.append(f"  - {item}")
    return "\n".join(lines)


def count_words(text: str) -> int:
    """Count the number of words in a text string."""
    return len(text.split())


def truncate(text: str, max_len: int = 50) -> str:
    """Truncate text to max_len characters, adding ellipsis if needed."""
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


def filter_by_category(items: List[Item], category: str) -> List[Item]:
    """Filter items by category."""
    return [item for item in items if item.category == category]


def sort_by_value(items: List[Item], descending: bool = True) -> List[Item]:
    """Sort items by value."""
    return sorted(items, key=lambda x: x.value, reverse=descending)


def aggregate_values(items: List[Item]) -> Dict[str, float]:
    """Aggregate values by category."""
    result: Dict[str, float] = {}
    for item in items:
        if item.category not in result:
            result[item.category] = 0.0
        result[item.category] += item.value
    return result


def search_items(items: List[Item], query: str, min_value: float = 0.0) -> SearchResult:
    """Search items by name and minimum value."""
    start = datetime.now()
    matches = [
        item
        for item in items
        if query.lower() in item.name.lower() and item.value >= min_value
    ]
    elapsed = (datetime.now() - start).total_seconds() * 1000
    return SearchResult(
        query=query,
        matches=matches,
        total_count=len(matches),
        search_time_ms=elapsed,
    )


def find_by_name(items: list, name: str) -> list:
    """Search through a list of Item objects and return all items whose name contains the search string (case-insensitive)."""
    search_term = name.lower()
    return [item for item in items if search_term in item.name.lower()]


def validate_item(item: Item) -> Tuple[bool, List[str]]:
    """Validate an item and return (is_valid, list_of_errors)."""
    errors = []
    if not item.name or not item.name.strip():
        errors.append("Name cannot be empty")
    if len(item.name) > 100:
        errors.append("Name cannot exceed 100 characters")
    if item.value < 0:
        errors.append("Value cannot be negative")
    if item.category not in ["default", "premium", "budget", "special"]:
        errors.append(f"Invalid category: {item.category}")
    return (len(errors) == 0, errors)


def export_to_json(items: List[Item], filepath: str) -> None:
    """Export items to a JSON file."""
    data = [item.to_dict() for item in items]
    with open(filepath, "w") as f:
        json.dump(data, f, indent=2)


def import_from_json(filepath: str) -> List[Item]:
    """Import items from a JSON file."""
    with open(filepath, "r") as f:
        data = json.load(f)
    return [Item.from_dict(d) for d in data]


def compute_statistics(items: List[Item]) -> Dict[str, float]:
    """Compute basic statistics over item values."""
    if not items:
        return {"count": 0, "mean": 0, "min": 0, "max": 0, "std": 0}
    values = [item.value for item in items]
    n = len(values)
    mean = sum(values) / n
    variance = sum((v - mean) ** 2 for v in values) / n if n > 1 else 0
    return {
        "count": n,
        "mean": round(mean, 2),
        "min": min(values),
        "max": max(values),
        "std": round(variance**0.5, 2),
    }


def merge_items(items_a: List[Item], items_b: List[Item]) -> List[Item]:
    """Merge two lists of items, deduplicating by name."""
    seen = set()
    result = []
    for item in items_a + items_b:
        if item.name not in seen:
            seen.add(item.name)
            result.append(item)
    return result


def batch_update_category(
    items: List[Item], new_category: str, name_filter: str = ""
) -> Dict[str, Any]:
    """Update category for items matching a name filter.

    Returns a dict with:
        - 'updated_items': List of new Item objects with updated category
        - 'count': Number of items updated
    """
    updated_items = []
    count = 0
    for item in items:
        if name_filter and name_filter.lower() not in item.name.lower():
            # Include unchanged item
            updated_items.append(item)
            continue
        # Create new item with updated category (immutable pattern)
        updated_item = Item(
            name=item.name,
            value=item.value,
            category=new_category,
            created_at=item.created_at,
            tags=item.tags.copy(),
        )
        updated_items.append(updated_item)
        count += 1
    return {"updated_items": updated_items, "count": count}


# ─── Main ──────────────────────────────────────────────────────


def main():
    """Demo entry point."""
    print(greet("World"))
    print(f"2 + 3 = {add(2, 3)}")
    print(f"4 * 5 = {multiply(4, 5)}")
    print(format_items(["apple", "banana", "cherry"]))
    print(f"Word count: {count_words('hello world foo bar')}")
    print(truncate("This is a long sentence that should be truncated", 20))

    # Demo with items
    items = [
        Item("Widget A", 10.5, "premium", tags=["metal", "large"]),
        Item("Widget B", 5.0, "budget", tags=["plastic", "small"]),
        Item("Gadget C", 15.0, "premium", tags=["metal", "medium"]),
        Item("Gadget D", 3.5, "default", tags=["plastic"]),
    ]

    print(f"\nPremium items: {filter_by_category(items, 'premium')}")
    print(f"Sorted by value: {sort_by_value(items)}")
    print(f"Aggregated: {aggregate_values(items)}")
    print(f"Statistics: {compute_statistics(items)}")

    # Search demo
    result = search_items(items, "gadget")
    print(f"Search 'gadget': {result.total_count} matches")


if __name__ == "__main__":
    main()
