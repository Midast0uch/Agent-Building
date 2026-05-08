import sys
sys.path.insert(0, ".")
from bootstrap.target_large import Store, Product

# Create store and test products
store = Store()
p1 = store.add_product('Apple', 'desc', 1.99, 'fruit')
p1.stock = 10
p2 = store.add_product('Banana', 'desc', 0.99, 'fruit')
p2.stock = 5

# Test backward compatibility
result = store.get_products_by_category('fruit')
assert len(result) == 2, f"Expected 2, got {len(result)}"
print("OK: backward compat")

# Test sort by name
result = store.get_products_by_category('fruit', sort_by='name')
assert result[0].name == 'Apple', f"Expected Apple, got {result[0].name}"
print("OK: sort by name")

# Test sort by price
result = store.get_products_by_category('fruit', sort_by='price')
assert result[0].name == 'Banana', f"Expected Banana (cheaper), got {result[0].name}"
print("OK: sort by price")

# Test sort by price descending
result = store.get_products_by_category('fruit', sort_by='price', descending=True)
assert result[0].name == 'Apple', f"Expected Apple (expensive), got {result[0].name}"
print("OK: sort by price desc")

# Test sort by stock
result = store.get_products_by_category('fruit', sort_by='stock')
assert result[0].name == 'Apple', f"Expected Apple (more stock), got {result[0].name}"
print("OK: sort by stock")

# Test limit
result = store.get_products_by_category('fruit', limit=1)
assert len(result) == 1, f"Expected 1, got {len(result)}"
print("OK: limit")

# Test combined sort and limit
result = store.get_products_by_category('fruit', sort_by='price', limit=1)
assert len(result) == 1, f"Expected 1, got {len(result)}"
print("OK: sort + limit")

print("ALL TESTS PASSED!")