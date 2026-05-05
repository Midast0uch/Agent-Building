"""Large target file for MCM experiments — simplified e-commerce backend."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class ShippingAddress:
    street: str
    city: str
    state: str
    zip_code: str
    country: str = "US"

    def to_dict(self) -> dict:
        return {
            "street": self.street,
            "city": self.city,
            "state": self.state,
            "zip_code": self.zip_code,
            "country": self.country,
        }

    def format_one_line(self) -> str:
        return f"{self.street}, {self.city}, {self.state} {self.zip_code}"


@dataclass
class User:
    user_id: str
    name: str
    email: str
    addresses: list[ShippingAddress] = field(default_factory=list)
    is_active: bool = True
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def add_address(self, address: ShippingAddress) -> None:
        self.addresses.append(address)

    def get_primary_address(self) -> Optional[ShippingAddress]:
        if self.addresses:
            return self.addresses[0]
        return None


@dataclass
class Product:
    product_id: str
    name: str
    description: str
    price: float
    category: str
    tags: list[str] = field(default_factory=list)
    is_available: bool = True

    def matches_query(self, query: str) -> bool:
        q = query.lower()
        return q in self.name.lower() or q in self.description.lower() or q in self.tags


@dataclass
class OrderItem:
    product_id: str
    quantity: int
    unit_price: float

    @property
    def subtotal(self) -> float:
        return self.quantity * self.unit_price


@dataclass
class Order:
    order_id: str
    user_id: str
    items: list[OrderItem] = field(default_factory=list)
    status: str = "pending"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    @property
    def total(self) -> float:
        return sum(item.subtotal for item in self.items)

    def add_item(self, item: OrderItem) -> None:
        self.items.append(item)

    def remove_item(self, product_id: str) -> bool:
        for i, item in enumerate(self.items):
            if item.product_id == product_id:
                self.items.pop(i)
                return True
        return False


@dataclass
class InventoryRecord:
    product_id: str
    quantity: int
    reorder_threshold: int = 10
    last_restocked: str = field(default_factory=lambda: datetime.now().isoformat())

    @property
    def needs_restock(self) -> bool:
        return self.quantity <= self.reorder_threshold


class Store:
    """Simplified e-commerce store backend."""

    def __init__(self):
        self._users: dict[str, User] = {}
        self._products: dict[str, Product] = {}
        self._orders: dict[str, Order] = {}
        self._inventory: dict[str, InventoryRecord] = {}
        self._next_user_id = 1
        self._next_product_id = 1
        self._next_order_id = 1

    def add_user(self, name: str, email: str) -> User:
        """Create a new user with auto-generated ID."""
        if not name or not name.strip():
            raise ValueError("Name cannot be empty")
        if not email or "@" not in email:
            raise ValueError("Invalid email address")
        user_id = f"U{self._next_user_id:04d}"
        self._next_user_id += 1
        user = User(user_id=user_id, name=name.strip(), email=email.strip())
        self._users[user_id] = user
        return user

    def find_user(self, user_id: str) -> Optional[User]:
        """Look up a user by ID."""
        return self._users.get(user_id)

    def update_user(self, user_id: str, **kwargs) -> Optional[User]:
        """Update user fields. Returns updated user or None if not found."""
        user = self._users.get(user_id)
        if not user:
            return None
        for key, value in kwargs.items():
            if hasattr(user, key) and key != "user_id":
                setattr(user, key, value)
        return user

    def delete_user(self, user_id: str) -> bool:
        """Delete a user. Returns True if found and deleted."""
        if user_id in self._users:
            del self._users[user_id]
            return True
        return False

    def list_users(self, active_only: bool = False) -> list[User]:
        """List all users, optionally filtering to active only."""
        if active_only:
            return [u for u in self._users.values() if u.is_active]
        return list(self._users.values())


    def add_product(self, name: str, description: str, price: float, category: str, tags: list[str] | None = None) -> Product:
        """Create a new product with auto-generated ID."""
        if not name or not name.strip():
            raise ValueError("Product name cannot be empty")
        if price < 0:
            raise ValueError("Price cannot be negative")
        product_id = f"P{self._next_product_id:04d}"
        self._next_product_id += 1
        product = Product(product_id=product_id, name=name.strip(), description=description.strip(), price=price, category=category.strip(), tags=tags or [])
        self._products[product_id] = product
        return product

    def find_product(self, product_id: str) -> Optional[Product]:
        """Look up a product by ID."""
        return self._products.get(product_id)

    def update_product(self, product_id: str, **kwargs) -> Optional[Product]:
        """Update product fields. Returns updated product or None if not found."""
        product = self._products.get(product_id)
        if not product:
            return None
        for key, value in kwargs.items():
            if hasattr(product, key) and key != "product_id":
                setattr(product, key, value)
        return product

    def search_products(self, query: str, category: str | None = None) -> list[Product]:
        """Search products by text query, optionally filtered by category."""
        results = []
        for product in self._products.values():
            if category and product.category.lower() != category.lower():
                continue
            if product.matches_query(query):
                results.append(product)
        return results

    def get_products_by_category(self, category: str, sort_by: str = 'name', descending: bool = False, limit: int | None = None) -> list[Product]:
        """Get all products in a given category.
        
        Args:
            category: The category to filter by.
            sort_by: Sort by 'name', 'price', or 'stock'. Default is 'name'.
            descending: If True, sort in descending order. Default is False.
            limit: Optional maximum number of results to return.
        
        Returns:
            List of products in the category.
        """
        results = [p for p in self._products.values() if p.category.lower() == category.lower()]
        
        # Sort results
        if sort_by == 'name':
            results.sort(key=lambda p: p.name.lower(), reverse=descending)
        elif sort_by == 'price':
            results.sort(key=lambda p: p.price, reverse=descending)
        elif sort_by == 'stock':
            results.sort(key=lambda p: self.check_stock(p.product_id), reverse=descending)
        
        # Apply limit if specified
        if limit is not None and limit > 0:
            results = results[:limit]
        
        return results

    def create_order(self, user_id: str, items: list[tuple[str, int]]) -> Optional[Order]:
        """Create a new order. Each item is (product_id, quantity). Returns None if user not found."""
        if user_id not in self._users:
            return None
        order_id = f"O{self._next_order_id:04d}"
        self._next_order_id += 1
        order = Order(order_id=order_id, user_id=user_id)
        for product_id, quantity in items:
            product = self._products.get(product_id)
            if product and product.is_available:
                order.add_item(OrderItem(product_id=product_id, quantity=quantity, unit_price=product.price))
        self._orders[order_id] = order
        return order

    def cancel_order(self, order_id: str) -> bool:
        """Cancel an order. Returns True if found and cancelled."""
        order = self._orders.get(order_id)
        if not order:
            return False
        if order.status in ("shipped", "delivered"):
            return False
        order.status = "cancelled"
        return True

    def get_order(self, order_id: str) -> Optional[Order]:
        """Look up an order by ID."""
        return self._orders.get(order_id)

    def list_orders(self, user_id: str | None = None, status: str | None = None) -> list[Order]:
        """List orders, optionally filtered by user and/or status."""
        results = list(self._orders.values())
        if user_id:
            results = [o for o in results if o.user_id == user_id]
        if status:
            results = [o for o in results if o.status == status]
        return results

    def calculate_order_total(self, order_id: str) -> Optional[float]:
        """Calculate the total for an order. Returns None if order not found."""
        order = self._orders.get(order_id)
        if not order:
            return None
        return order.total

    def add_inventory(self, product_id: str, quantity: int, reorder_threshold: int = 10) -> Optional[InventoryRecord]:
        """Add or update inventory for a product. Returns None if product not found."""
        if product_id not in self._products:
            return None
        if product_id in self._inventory:
            self._inventory[product_id].quantity += quantity
            self._inventory[product_id].last_restocked = datetime.now().isoformat()
        else:
            record = InventoryRecord(product_id=product_id, quantity=quantity, reorder_threshold=reorder_threshold)
            self._inventory[product_id] = record
        return self._inventory[product_id]

    def get_inventory(self, product_id: str) -> Optional[InventoryRecord]:
        """Get inventory record for a product."""
        return self._inventory.get(product_id)

    def check_stock(self, product_id: str) -> int:
        """Check stock level for a product. Returns -1 if not in inventory."""
        record = self._inventory.get(product_id)
        if record:
            return record.quantity
        return -1

    def restock_product(self, product_id: str, quantity: int) -> bool:
        """Restock a product. Returns False if product not in inventory."""
        if product_id not in self._inventory:
            return False
        self._inventory[product_id].quantity += quantity
        self._inventory[product_id].last_restocked = datetime.now().isoformat()
        return True

    def get_inventory_value(self) -> float:
        """Calculate total value of all inventory (sum of product.price * inventory.quantity)."""
        total_value = 0.0
        for product_id, record in self._inventory.items():
            product = self._products.get(product_id)
            if product:
                total_value += product.price * record.quantity
        return total_value

    def get_sales_report(self, start_date: str | None = None, end_date: str | None = None) -> dict:
        """Generate a sales report with totals and order counts."""
        orders = list(self._orders.values())
        if start_date:
            orders = [o for o in orders if o.created_at >= start_date]
        if end_date:
            orders = [o for o in orders if o.created_at <= end_date]
        completed = [o for o in orders if o.status == "delivered"]
        total_revenue = sum(o.total for o in completed)
        return {
            "total_orders": len(orders),
            "completed_orders": len(completed),
            "total_revenue": total_revenue,
            "average_order_value": total_revenue / len(completed) if completed else 0,
        }

    def get_top_products(self, limit: int = 10) -> list[tuple[str, int]]:
        """Get top products by total quantity sold across all delivered orders."""
        product_sales: dict[str, int] = {}
        for order in self._orders.values():
            if order.status != "delivered":
                continue
            for item in order.items:
                product_sales[item.product_id] = product_sales.get(item.product_id, 0) + item.quantity
        sorted_sales = sorted(product_sales.items(), key=lambda x: x[1], reverse=True)
        return sorted_sales[:limit]

    def get_user_order_history(self, user_id: str) -> list[dict]:
        """Get order history for a user with product details."""
        user_orders = [o for o in self._orders.values() if o.user_id == user_id]
        history = []
        for order in user_orders:
            items_info = []
            for item in order.items:
                product = self._products.get(item.product_id)
                items_info.append({"product_id": item.product_id, "product_name": product.name if product else "Unknown", "quantity": item.quantity, "unit_price": item.unit_price, "subtotal": item.subtotal})
            history.append({"order_id": order.order_id, "status": order.status, "total": order.total, "items": items_info, "created_at": order.created_at})
        return history

    def get_low_stock_products(self) -> list[tuple[str, int]]:
        """Get all products that need restocking."""
        return [(pid, rec.quantity) for pid, rec in self._inventory.items() if rec.needs_restock]

    def get_all_categories(self) -> list[str]:
        """Get unique list of all product categories."""
        return list(set(p.category for p in self._products.values()))

    def count_records(self) -> dict[str, int]:
        """Count all record types in the store."""
        return {"users": len(self._users), "products": len(self._products), "orders": len(self._orders), "inventory": len(self._inventory)}
