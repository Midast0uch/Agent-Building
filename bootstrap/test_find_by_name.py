#!/usr/bin/env python3
"""Tests for find_by_name function in target_medium.py"""

from target_medium import Item, find_by_name


def test_find_by_name_exact_match():
    """Test exact name match."""
    items = [Item(name="Apple", value=1.0), Item(name="Banana", value=2.0)]
    result = find_by_name(items, "Apple")
    assert len(result) == 1
    assert result[0].name == "Apple"


def test_find_by_name_case_insensitive():
    """Test case-insensitive search."""
    items = [Item(name="Apple", value=1.0), Item(name="BANANA", value=2.0)]
    result = find_by_name(items, "banana")
    assert len(result) == 1
    assert result[0].name == "BANANA"


def test_find_by_name_partial_match():
    """Test partial name match."""
    items = [Item(name="Apple", value=1.0), Item(name="Apricot", value=2.0), Item(name="Banana", value=3.0)]
    result = find_by_name(items, "ap")
    assert len(result) == 2
    assert [r.name for r in result] == ["Apple", "Apricot"]


def test_find_by_name_no_match():
    """Test no match returns empty list."""
    items = [Item(name="Apple", value=1.0), Item(name="Banana", value=2.0)]
    result = find_by_name(items, "xyz")
    assert result == []


def test_find_by_name_empty_list():
    """Test empty list returns empty list."""
    result = find_by_name([], "apple")
    assert result == []


if __name__ == "__main__":
    test_find_by_name_exact_match()
    test_find_by_name_case_insensitive()
    test_find_by_name_partial_match()
    test_find_by_name_no_match()
    test_find_by_name_empty_list()
    print("All tests passed!")