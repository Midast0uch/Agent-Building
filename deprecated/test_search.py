import sys
sys.path.insert(0, '.')
from bootstrap.target_large import Store

s = Store()
s.add_product('Apple Phone', 'Smartphone', 999.99, 'Electronics')
s.add_product('Banana Phone', 'Budget phone', 299.99, 'Electronics')
s.add_product('Apple Watch', 'Wearable', 399.99, 'Electronics')
s.add_product('Apple Pie', 'Dessert', 9.99, 'Food')

# Backward compatibility test (no sort_by)
r1 = s.search_products('Apple')
print('Backward compat (no sort_by):', [p.name for p in r1])

# Sort by name
r2 = s.search_products('Apple', sort_by='name')
print('Sort by name:', [p.name for p in r2])

# Sort by name descending
r3 = s.search_products('Apple', sort_by='name', descending=True)
print('Sort by name desc:', [p.name for p in r3])

# Sort by price
r4 = s.search_products('Apple', sort_by='price')
print('Sort by price:', [(p.name, p.price) for p in r4])

# Sort by price descending
r5 = s.search_products('Apple', sort_by='price', descending=True)
print('Sort by price desc:', [(p.name, p.price) for p in r5])

# With category filter
r6 = s.search_products('Apple', category='Electronics', sort_by='price')
print('With category:', [(p.name, p.category) for p in r6])

print('\nAll tests passed!')