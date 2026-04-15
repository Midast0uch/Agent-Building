#!/usr/bin/env python3
"""Small target module for MCM experiments.

This file is intentionally ~50 lines to test whether smaller target files
improve agent efficiency by reducing context growth from file reads.
"""


def greet(name: str) -> str:
    """Return a greeting message."""
    return f"Hello, {name}!"


def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b


def subtract(a: int, b: int) -> int:
    """Subtract b from a."""
    return a - b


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


def main():
    """Demo entry point."""
    print(greet("World"))
    print(f"2 + 3 = {add(2, 3)}")
    print(f"4 * 5 = {multiply(4, 5)}")
    print(format_items(["apple", "banana", "cherry"]))
    print(f"Word count: {count_words('hello world foo bar')}")
    print(truncate("This is a long sentence that should be truncated", 20))


if __name__ == "__main__":
    main()
