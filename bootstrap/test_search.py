from target_large import Store, Product

s = Store()
p1 = Product(product_id='1', name='Laptop Pro', description='High-end laptop', price=1500.0, category='electronics')
p2 = Product(product_id='2', name='Laptop Air', description='Lightweight laptop', price=999.0, category='electronics')
s._products = {'1': p1, '2': p2}

# Test 1: backward compat - call without sort_by
r1 = s.search_products('laptop')
assert len(r1) == 2, f"Expected 2 results, got {len(r1)}"
print('Test 1 PASSED: backward compat works')

# Test 2: sort by price ascending
r2 = s.search_products('laptop', sort_by='price')
assert r2[0].name == 'Laptop Air', f"Expected Laptop Air first, got {r2[0].name}"
assert r2[1].name == 'Laptop Pro', f"Expected Laptop Pro second, got {r2[1].name}"
print('Test 2 PASSED: price ascending works')

# Test 3: sort by price descending
r3 = s.search_products('laptop', sort_by='price', descending=True)
assert r3[0].name == 'Laptop Pro', f"Expected Laptop Pro first, got {r3[0].name}"
assert r3[1].name == 'Laptop Air', f"Expected Laptop Air second, got {r3[1].name}"
print('Test 3 PASSED: price descending works')

# Test 4: sort by name
r4 = s.search_products('laptop', sort_by='name')
assert r4[0].name == 'Laptop Air', f"Expected Laptop Air first, got {r4[0].name}"
print('Test 4 PASSED: name sorting works')

# Test 5: sort by relevance (default)
r5 = s.search_products('laptop', sort_by='relevance')
assert len(r5) == 2
print('Test 5 PASSED: relevance sorting works')

# Test 6: with category filter
r6 = s.search_products('laptop', category='electronics', sort_by='price')
assert len(r6) == 2
print('Test 6 PASSED: category filter with sorting works')

print('\n=== All tests passed! ===')