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


def count_vowels(text: str) -> int:
    """Count vowels (a, e, i, o, u) in the text string."""
    return sum(1 for char in text.lower() if char in 'aeiou')


def main():
    """Demo entry point."""
    print(greet("World"))
    print(f"2 + 3 = {add(2, 3)}")


if __name__ == "__main__":
    main()
