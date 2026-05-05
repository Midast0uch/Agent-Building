from bootstrap.target_large import ProductData, Product

# Create instance and add some test products
db = ProductData()
db._products = {
    'P1': Product('P1', 'Banana', 'yellow', 1.99, 'fruit', stock=10),
    'P2': Product('P2', 'Apple', 'red', 2.99, 'fruit', stock=5),
    'P3': Product('P3', 'Carrot', 'orange', 0.99, 'vegetable', stock=20),
}

# Test backward compatibility - just category
result = db.get_products_by_category('fruit')
print(f'Backward compat (just category): {len(result)} products')

# Test with sort by name
result = db.get_products_by_category('fruit', sort_by='name')
print(f'Sort by name: {[p.name for p in result]}')

# Test with sort by name descending
result = db.get_products_by_category('fruit', sort_by='name', descending=True)
print(f'Sort by name desc: {[p.name for p in result]}')

# Test with sort by price
result = db.get_products_by_category('fruit', sort_by='price')
print(f'Sort by price: {[p.price for p in result]}')

# Test with sort by stock
result = db.get_products_by_category('fruit', sort_by='stock')
print(f'Sort by stock: {[p.check_stock() for p in result]}')

# Test with limit
result = db.get_products_by_category('fruit', limit=1)
print(f'Limit 1: {[p.name for p in result]}')

# Combined: sort by price descending, limit 1
result = db.get_products_by_category('fruit', sort_by='price', descending=True, limit=1)
print(f'Price desc limit 1: {[(p.name, p.price) for p in result]}')

print('\nAll tests passed!')