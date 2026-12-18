"""
Database seed script for SmartDine AI.
Creates:
- 1 demo restaurant ('Spice Garden Kitchen')
- 5 staff users (owner, manager, chef, waiter, cashier)
- 5 tables
- 3 categories
- 10 menu items
"""
import sys
from decimal import Decimal
from pathlib import Path

# Ensure backend directory is in sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.core.database import SessionLocal
from app.core.security import get_password_hash
from app.models.restaurant import Restaurant
from app.models.user import User, UserRole
from app.models.table import Table, TableStatus
from app.models.menu import Category, MenuItem


def seed():
    db = SessionLocal()
    try:
        print("Checking for existing demo restaurant...")
        restaurant = db.query(Restaurant).filter(Restaurant.slug == "spice-garden").first()
        if not restaurant:
            restaurant = Restaurant(
                name="Spice Garden Kitchen",
                slug="spice-garden",
                phone="+91 98765 43210",
                email="contact@spicegarden.com",
                address="123 Food Street, Indiranagar, Bengaluru, Karnataka 560038",
                gstin="29ABCDE1234F1Z5",
                fssai_license="11223344556677",
                currency="INR",
                is_active=True
            )
            db.add(restaurant)
            db.flush()
            print(f"Created restaurant: {restaurant.name} (id={restaurant.id})")
        else:
            print(f"Restaurant already exists: {restaurant.name} (id={restaurant.id})")

        # 5 Staff Users (all have password "Password123!")
        default_password = "Password123!"
        hashed_pw = get_password_hash(default_password)

        staff_data = [
            ("owner@spicegarden.com", "Rajesh Sharma", UserRole.owner, "+91 98000 00001"),
            ("manager@spicegarden.com", "Priya Patel", UserRole.manager, "+91 98000 00002"),
            ("chef@spicegarden.com", "Vikram Singh", UserRole.chef, "+91 98000 00003"),
            ("waiter@spicegarden.com", "Amit Kumar", UserRole.waiter, "+91 98000 00004"),
            ("cashier@spicegarden.com", "Sunita Rao", UserRole.cashier, "+91 98000 00005"),
        ]

        for email, full_name, role, phone in staff_data:
            existing_user = db.query(User).filter(
                User.restaurant_id == restaurant.id,
                User.email == email
            ).first()
            if not existing_user:
                new_user = User(
                    restaurant_id=restaurant.id,
                    email=email,
                    hashed_password=hashed_pw,
                    full_name=full_name,
                    role=role,
                    phone=phone,
                    is_active=True
                )
                db.add(new_user)
                print(f"Created user: {email} ({role.value})")

        # 5 Tables
        tables_data = [
            ("T1", 2, "qr_table_01_sgk"),
            ("T2", 4, "qr_table_02_sgk"),
            ("T3", 4, "qr_table_03_sgk"),
            ("T4", 6, "qr_table_04_sgk"),
            ("T5", 8, "qr_table_05_sgk"),
        ]

        for table_number, capacity, qr_token in tables_data:
            existing_table = db.query(Table).filter(
                Table.restaurant_id == restaurant.id,
                Table.table_number == table_number
            ).first()
            if not existing_table:
                new_table = Table(
                    restaurant_id=restaurant.id,
                    table_number=table_number,
                    capacity=capacity,
                    qr_code_token=qr_token,
                    status=TableStatus.available,
                    is_active=True
                )
                db.add(new_table)
                print(f"Created table: {table_number} (capacity={capacity})")

        # 3 Categories
        categories_data = [
            ("Starters", "Appetizing snacks and small bites", 1),
            ("Main Course", "Authentic curries, biryanis, and Indian breads", 2),
            ("Beverages", "Refreshing drinks and hot beverages", 3),
        ]

        categories_map = {}
        for cat_name, desc, order in categories_data:
            category = db.query(Category).filter(
                Category.restaurant_id == restaurant.id,
                Category.name == cat_name
            ).first()
            if not category:
                category = Category(
                    restaurant_id=restaurant.id,
                    name=cat_name,
                    description=desc,
                    display_order=order,
                    is_active=True
                )
                db.add(category)
                db.flush()
                print(f"Created category: {cat_name}")
            categories_map[cat_name] = category

        # 10 Menu Items
        menu_items_data = [
            # Starters
            ("Paneer Tikka", "Starters", "Cottage cheese marinated in yogurt and Indian spices, grilled in tandoor.", Decimal("240.00"), True, 15),
            ("Crispy Corn", "Starters", "Golden fried sweet corn tossed with bell peppers and tangy seasoning.", Decimal("180.00"), True, 12),
            ("Chicken Wings", "Starters", "Crispy juicy chicken wings glazed with signature spicy sauce.", Decimal("290.00"), False, 20),
            # Main Course
            ("Dal Makhani", "Main Course", "Slow-cooked black lentils in rich creamy butter gravy.", Decimal("260.00"), True, 15),
            ("Butter Chicken", "Main Course", "Tender chicken cooked in mildly spiced tomato-butter cream gravy.", Decimal("340.00"), False, 20),
            ("Paneer Butter Masala", "Main Course", "Paneer cubes simmered in creamy onion tomato gravy.", Decimal("290.00"), True, 18),
            ("Veg Dum Biryani", "Main Course", "Aromatic basmati rice cooked with fresh seasonal vegetables and spices.", Decimal("250.00"), True, 25),
            ("Butter Naan", "Main Course", "Traditional Indian flatbread made of refined flour, baked with butter.", Decimal("60.00"), True, 8),
            # Beverages
            ("Mango Lassi", "Beverages", "Thick chilled yogurt beverage flavored with sweet mango pulp.", Decimal("110.00"), True, 5),
            ("Masala Chai", "Beverages", "Traditional Indian spiced milk tea brewed with ginger and cardamom.", Decimal("40.00"), True, 5),
        ]

        for name, cat_name, desc, price, is_veg, prep_time in menu_items_data:
            category = categories_map[cat_name]
            existing_item = db.query(MenuItem).filter(
                MenuItem.restaurant_id == restaurant.id,
                MenuItem.name == name
            ).first()
            if not existing_item:
                new_item = MenuItem(
                    restaurant_id=restaurant.id,
                    category_id=category.id,
                    name=name,
                    description=desc,
                    price=price,
                    is_veg=is_veg,
                    is_available=True,
                    preparation_time_minutes=prep_time
                )
                db.add(new_item)
                print(f"Created menu item: {name} (₹{price})")

        db.commit()
        print("\nDatabase seeded successfully!")

    except Exception as e:
        db.rollback()
        print(f"Error seeding database: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed()
