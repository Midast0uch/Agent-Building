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


def main():
    """Demo entry point."""
    print(greet("World"))
    print(f"2 + 3 = {add(2, 3)}")


if __name__ == "__main__":
    main()
