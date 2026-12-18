# SmartDine AI — Phase 2 Implementation Plan: Database and Authentication

**Document Version:** 1.0  
**Status:** Awaiting Approval  
**Scope:** Phase 2 only (SQLAlchemy 2.x models for all 13 core tables, Alembic migrations for SQLite & MySQL, database seeding script, JWT authentication, role-based and restaurant-scoped access control dependencies, Pydantic v2 schemas, and automated test suite).

---

## 1. Overview & Key Objectives

1. **Multi-Tenant Foundation**: Ensure all core models contain `restaurant_id` with foreign keys and composite indexes for tenant-isolated querying.
2. **Financial Precision**: Use `Numeric(10, 2)` / Python `Decimal` for all pricing, taxes, discounts, totals, and balances. Float is strictly prohibited.
3. **Database Portability**: Configure Alembic with `render_as_batch=True` so migrations run seamlessly on SQLite (dev) and MySQL 8 (production).
4. **Secure Authentication & RBAC**:
   - Industry-standard password hashing using `bcrypt`.
   - JWT tokens: 15-minute Access Token, 7-day Refresh Token with cryptographic signature.
   - Declarative role enforcement (`require_roles("owner", "manager")`).
   - Restaurant tenant verification (`verify_restaurant_access`) preventing cross-tenant leakage.
5. **Data Protection**: Strict Pydantic v2 schema isolation preventing password hashes from ever leaving the backend.

---

## 2. Files to Create and Modify

```text
smartdine/
├── .env.example                               # Add JWT secret, algorithm, token expiry settings
├── .env                                       # Local dev JWT settings
├── backend/
│   ├── requirements.txt                       # Add alembic, pyjwt, bcrypt/passlib
│   ├── alembic.ini                            # Alembic configuration
│   ├── migrations/
│   │   ├── env.py                             # Alembic migration runner (batch mode for SQLite)
│   │   ├── script.py.mako                     # Migration template
│   │   └── versions/
│   │       └── 001_initial_phase2_schema.py   # Initial baseline migration for 13 tables
│   ├── scripts/
│   │   ├── __init__.py
│   │   └── seed_db.py                         # Database seed script (1 restaurant, 5 staff, 5 tables, 3 categories, 10 items)
│   ├── app/
│   │   ├── core/
│   │   │   ├── config.py                      # Update with JWT secret, algorithm, expiry settings
│   │   │   ├── database.py                    # Base model, session helpers
│   │   │   └── security.py                    # Password hashing (bcrypt) and JWT encode/decode logic
│   │   ├── api/
│   │   │   ├── deps.py                        # get_db, get_current_user, require_roles, verify_restaurant_access
│   │   │   └── auth.py                        # POST /auth/login, POST /auth/refresh, GET /auth/me
│   │   ├── models/
│   │   │   ├── __init__.py                    # Export all 13 models for Alembic auto-discovery
│   │   │   ├── base.py                        # TimestampMixin (created_at, updated_at)
│   │   │   ├── restaurant.py                  # Restaurant model
│   │   │   ├── user.py                        # User model (roles: owner, manager, chef, waiter, cashier)
│   │   │   ├── table.py                       # Table and TableSession models
│   │   │   ├── menu.py                        # Category, MenuItem, Modifier models
│   │   │   ├── order.py                       # Order and OrderItem models
│   │   │   ├── payment.py                     # Payment and Invoice models
│   │   │   ├── review.py                      # Review model
│   │   │   └── inventory.py                   # InventoryItem model
│   │   ├── schemas/
│   │   │   ├── __init__.py                    # Export schemas
│   │   │   ├── auth.py                        # Token, TokenPayload, LoginRequest, RefreshRequest
│   │   │   └── user.py                        # UserRead, UserCreate, UserUpdate
│   │   └── main.py                            # Register auth router
│   └── tests/
│       ├── conftest.py                        # Pytest test fixtures (isolated SQLite test db, test users, tokens)
│       └── test_auth.py                       # Auth & RBAC unit and integration tests
└── docs/
    └── PHASE2_PLAN.md                         # This implementation plan
```

---

## 3. Database Schema (13 Core Tables)

All tables inherit from `TimestampMixin`:
- `created_at`: `DateTime(timezone=True)`, server default `utcnow`
- `updated_at`: `DateTime(timezone=True)`, server default `utcnow`, onupdate `utcnow`

### Enums
- **UserRole**: `owner`, `manager`, `chef`, `waiter`, `cashier`
- **TableStatus**: `available`, `occupied`, `reserved`, `inactive`
- **SessionStatus**: `active`, `completed`, `expired`
- **OrderStatus**: `PLACED`, `ACCEPTED`, `PREPARING`, `READY`, `SERVED`, `COMPLETED`, `CANCELLED`
- **PaymentStatus**: `PENDING`, `SUCCESSFUL`, `FAILED`, `REFUNDED`
- **PaymentMethod**: `RAZORPAY`, `CASH`, `UPI`, `CARD`
- **InvoiceStatus**: `DRAFT`, `ISSUED`, `PAID`, `CANCELLED`

---

### Detailed Table Definitions

#### 1. `restaurants`
Root tenant entity.
- `id`: `Integer`, Primary Key, autoincrement
- `name`: `String(120)`, Not Null
- `slug`: `String(120)`, Unique, Not Null, Index
- `phone`: `String(20)`, Nullable
- `email`: `String(120)`, Nullable
- `address`: `Text`, Nullable
- `gstin`: `String(15)`, Nullable (GST Identification Number for invoices)
- `fssai_license`: `String(20)`, Nullable (Food safety license)
- `currency`: `String(3)`, Default `'INR'`
- `is_active`: `Boolean`, Default `True`
- **Relationships:** `users`, `tables`, `categories`, `menu_items`, `orders`, `inventory_items`

#### 2. `users`
Staff and system users with role-based access.
- `id`: `Integer`, Primary Key, autoincrement
- `restaurant_id`: `Integer`, ForeignKey(`restaurants.id`, ondelete=`CASCADE`), Not Null, Index
- `email`: `String(120)`, Not Null, Index
- `hashed_password`: `String(255)`, Not Null
- `full_name`: `String(100)`, Not Null
- `role`: `Enum(UserRole)`, Not Null
- `phone`: `String(20)`, Nullable
- `is_active`: `Boolean`, Default `True`
- **Constraints/Indexes:** UniqueConstraint(`restaurant_id`, `email`, name=`uq_users_restaurant_email`)
- **Relationships:** `restaurant`

#### 3. `tables`
Physical dining tables in each restaurant.
- `id`: `Integer`, Primary Key, autoincrement
- `restaurant_id`: `Integer`, ForeignKey(`restaurants.id`, ondelete=`CASCADE`), Not Null, Index
- `table_number`: `String(20)`, Not Null
- `capacity`: `Integer`, Default 4, Not Null
- `qr_code_token`: `String(128)`, Unique, Not Null, Index (Cryptographically signed table identifier)
- `status`: `Enum(TableStatus)`, Default `'available'`, Not Null
- `is_active`: `Boolean`, Default `True`
- **Constraints/Indexes:** UniqueConstraint(`restaurant_id`, `table_number`, name=`uq_tables_restaurant_number`)
- **Relationships:** `restaurant`, `sessions`

#### 4. `table_sessions`
Active dining customer sessions initiated via table QR scan.
- `id`: `Integer`, Primary Key, autoincrement
- `restaurant_id`: `Integer`, ForeignKey(`restaurants.id`, ondelete=`CASCADE`), Not Null, Index
- `table_id`: `Integer`, ForeignKey(`tables.id`, ondelete=`CASCADE`), Not Null, Index
- `session_token`: `String(128)`, Unique, Not Null, Index (Customer auth token)
- `customer_name`: `String(100)`, Nullable
- `customer_phone`: `String(20)`, Nullable
- `status`: `Enum(SessionStatus)`, Default `'active'`, Not Null
- `expires_at`: `DateTime(timezone=True)`, Not Null
- **Relationships:** `table`, `orders`

#### 5. `categories`
Hierarchical menu categories (e.g., Starters, Main Course, Beverages).
- `id`: `Integer`, Primary Key, autoincrement
- `restaurant_id`: `Integer`, ForeignKey(`restaurants.id`, ondelete=`CASCADE`), Not Null, Index
- `name`: `String(80)`, Not Null
- `description`: `Text`, Nullable
- `display_order`: `Integer`, Default 0
- `is_active`: `Boolean`, Default `True`
- **Constraints/Indexes:** Index on (`restaurant_id`, `display_order`)
- **Relationships:** `restaurant`, `menu_items`

#### 6. `menu_items`
Dishes and drinks offered by the restaurant.
- `id`: `Integer`, Primary Key, autoincrement
- `restaurant_id`: `Integer`, ForeignKey(`restaurants.id`, ondelete=`CASCADE`), Not Null, Index
- `category_id`: `Integer`, ForeignKey(`categories.id`, ondelete=`RESTRICT`), Not Null, Index
- `name`: `String(120)`, Not Null
- `description`: `Text`, Nullable
- `price`: `Numeric(10, 2)`, Not Null
- `is_veg`: `Boolean`, Default `True`
- `is_available`: `Boolean`, Default `True`
- `image_url`: `String(255)`, Nullable
- `preparation_time_minutes`: `Integer`, Default 15
- **Constraints/Indexes:** Index on (`restaurant_id`, `category_id`, `is_available`)
- **Relationships:** `category`, `modifiers`, `order_items`

#### 7. `modifiers`
Customization options for menu items (e.g., Extra Cheese, Spice Level).
- `id`: `Integer`, Primary Key, autoincrement
- `restaurant_id`: `Integer`, ForeignKey(`restaurants.id`, ondelete=`CASCADE`), Not Null, Index
- `menu_item_id`: `Integer`, ForeignKey(`menu_items.id`, ondelete=`CASCADE`), Not Null, Index
- `group_name`: `String(50)`, Not Null (e.g., "Size", "Add-ons")
- `name`: `String(80)`, Not Null
- `price_delta`: `Numeric(10, 2)`, Default 0.00, Not Null (Additional cost)
- `is_available`: `Boolean`, Default `True`
- **Relationships:** `menu_item`

#### 8. `orders`
Customer orders placed during a dining session.
- `id`: `Integer`, Primary Key, autoincrement
- `restaurant_id`: `Integer`, ForeignKey(`restaurants.id`, ondelete=`CASCADE`), Not Null, Index
- `table_session_id`: `Integer`, ForeignKey(`table_sessions.id`, ondelete=`RESTRICT`), Not Null, Index
- `order_number`: `String(32)`, Unique, Not Null, Index
- `status`: `Enum(OrderStatus)`, Default `'PLACED'`, Not Null, Index
- `subtotal`: `Numeric(10, 2)`, Not Null
- `tax_amount`: `Numeric(10, 2)`, Default 0.00, Not Null
- `discount_amount`: `Numeric(10, 2)`, Default 0.00, Not Null
- `total_amount`: `Numeric(10, 2)`, Not Null
- `special_notes`: `Text`, Nullable
- **Constraints/Indexes:** Index on (`restaurant_id`, `status`, `created_at`)
- **Relationships:** `restaurant`, `table_session`, `order_items`, `payments`, `invoice`

#### 9. `order_items`
Individual line items inside an order.
- `id`: `Integer`, Primary Key, autoincrement
- `restaurant_id`: `Integer`, ForeignKey(`restaurants.id`, ondelete=`CASCADE`), Not Null, Index
- `order_id`: `Integer`, ForeignKey(`orders.id`, ondelete=`CASCADE`), Not Null, Index
- `menu_item_id`: `Integer`, ForeignKey(`menu_items.id`, ondelete=`RESTRICT`), Not Null, Index
- `item_name`: `String(120)`, Not Null (Snapshot of item name at order time)
- `unit_price`: `Numeric(10, 2)`, Not Null
- `quantity`: `Integer`, Default 1, Not Null
- `subtotal`: `Numeric(10, 2)`, Not Null
- `selected_modifiers`: `JSON`, Nullable (Snapshot of selected modifiers & price deltas)
- **Relationships:** `order`, `menu_item`

#### 10. `payments`
Payment transactions recorded for orders.
- `id`: `Integer`, Primary Key, autoincrement
- `restaurant_id`: `Integer`, ForeignKey(`restaurants.id`, ondelete=`CASCADE`), Not Null, Index
- `order_id`: `Integer`, ForeignKey(`orders.id`, ondelete=`RESTRICT`), Not Null, Index
- `amount`: `Numeric(10, 2)`, Not Null
- `method`: `Enum(PaymentMethod)`, Not Null
- `status`: `Enum(PaymentStatus)`, Default `'PENDING'`, Not Null, Index
- `razorpay_order_id`: `String(100)`, Nullable, Index
- `razorpay_payment_id`: `String(100)`, Nullable, Index
- `razorpay_signature`: `String(255)`, Nullable
- **Relationships:** `order`

#### 11. `invoices`
Formal GST-compliant digital invoices generated upon order completion.
- `id`: `Integer`, Primary Key, autoincrement
- `restaurant_id`: `Integer`, ForeignKey(`restaurants.id`, ondelete=`CASCADE`), Not Null, Index
- `order_id`: `Integer`, ForeignKey(`orders.id`, ondelete=`RESTRICT`), Unique, Not Null, Index
- `invoice_number`: `String(50)`, Unique, Not Null, Index (e.g. `INV-2026-00001`)
- `status`: `Enum(InvoiceStatus)`, Default `'ISSUED'`, Not Null
- `subtotal`: `Numeric(10, 2)`, Not Null
- `cgst_rate`: `Numeric(5, 2)`, Default 2.50, Not Null (Central GST percentage)
- `cgst_amount`: `Numeric(10, 2)`, Not Null
- `sgst_rate`: `Numeric(5, 2)`, Default 2.50, Not Null (State GST percentage)
- `sgst_amount`: `Numeric(10, 2)`, Not Null
- `discount_amount`: `Numeric(10, 2)`, Default 0.00, Not Null
- `grand_total`: `Numeric(10, 2)`, Not Null
- `customer_name`: `String(100)`, Nullable
- `customer_gstin`: `String(15)`, Nullable
- **Relationships:** `order`, `restaurant`

#### 12. `reviews`
Customer ratings and feedback left at the end of a session.
- `id`: `Integer`, Primary Key, autoincrement
- `restaurant_id`: `Integer`, ForeignKey(`restaurants.id`, ondelete=`CASCADE`), Not Null, Index
- `order_id`: `Integer`, ForeignKey(`orders.id`, ondelete=`CASCADE`), Nullable, Index
- `rating`: `Integer`, Not Null (1 to 5)
- `comment`: `Text`, Nullable
- `is_public`: `Boolean`, Default `True`
- **Relationships:** `order`, `restaurant`

#### 13. `inventory_items`
Stock tracking for restaurant supplies and menu ingredients.
- `id`: `Integer`, Primary Key, autoincrement
- `restaurant_id`: `Integer`, ForeignKey(`restaurants.id`, ondelete=`CASCADE`), Not Null, Index
- `item_name`: `String(100)`, Not Null
- `unit`: `String(20)`, Not Null (e.g., "kg", "liters", "pcs")
- `current_stock`: `Numeric(10, 2)`, Default 0.00, Not Null
- `reorder_threshold`: `Numeric(10, 2)`, Default 5.00, Not Null
- `cost_per_unit`: `Numeric(10, 2)`, Nullable
- **Constraints/Indexes:** UniqueConstraint(`restaurant_id`, `item_name`, name=`uq_inventory_restaurant_item`)
- **Relationships:** `restaurant`

---

## 4. Alembic Migration Setup

1. **Alembic Configuration (`alembic.ini`)**:
   - Reads database connection dynamically from `app.core.config.settings.DATABASE_URL`.
2. **Environment Runner (`migrations/env.py`)**:
   - Imports all models from `app.models` to set `target_metadata = Base.metadata`.
   - Configures SQLite compatibility:
     ```python
     with context.begin_transaction():
         context.run_migrations(render_as_batch=True)
     ```
   - This ensures constraints, foreign keys, and column modifications work reliably on both SQLite and MySQL without schema rewrite errors.

---

## 5. Seed Script Specification (`backend/scripts/seed_db.py`)

A standalone runnable script (`python -m scripts.seed_db`) that populates initial demo data idempotently:
1. **1 Demo Restaurant**:
   - Name: `"Spice Garden Kitchen"`
   - Slug: `"spice-garden"`
   - GSTIN: `"27AABCU9603R1ZM"`
   - FSSAI: `"10019022009876"`
2. **5 Staff Users** (hashed with bcrypt, default password: `"Password123!"`):
   - Owner: `owner@spicegarden.com` (`role="owner"`)
   - Manager: `manager@spicegarden.com` (`role="manager"`)
   - Chef: `chef@spicegarden.com` (`role="chef"`)
   - Waiter: `waiter@spicegarden.com` (`role="waiter"`)
   - Cashier: `cashier@spicegarden.com` (`role="cashier"`)
3. **5 Tables**:
   - Tables 1 to 5, capacity 2 to 6, with pre-generated cryptographically signed tokens (`table_token_<uuid>`).
4. **3 Menu Categories**:
   - `"Starters"`, `"Main Course"`, `"Beverages"`
5. **10 Menu Items**:
   - Starters: Paneer Tikka (₹240), Crispy Corn (₹180), Chicken Wings (₹290)
   - Main Course: Dal Makhani (₹260), Butter Chicken (₹340), Paneer Butter Masala (₹290), Veg Biryani (₹250), Garlic Naan (₹60)
   - Beverages: Mango Lassi (₹110), Masala Chai (₹40)
   - Configured with realistic prices (Decimal), veg/non-veg flags, and preparation times.

---

## 6. Authentication & RBAC Design

### JWT & Cryptography Design
- **Hashing**: `passlib.context.CryptContext(schemes=["bcrypt"], deprecated="auto")`.
- **Access Token**:
  - Expiration: **15 minutes**
  - Payload claims:
    - `sub`: User ID (`str`)
    - `email`: User email
    - `role`: User role (`str`)
    - `restaurant_id`: Associated restaurant tenant ID (`int`)
    - `type`: `"access"`
    - `exp`: Unix expiration timestamp
- **Refresh Token**:
  - Expiration: **7 days**
  - Payload claims:
    - `sub`: User ID (`str`)
    - `type`: `"refresh"`
    - `exp`: Unix expiration timestamp
- **Environment Variables Added**:
  ```dotenv
  JWT_SECRET_KEY=smartdine-super-secret-development-key-change-in-prod-2026
  JWT_ALGORITHM=HS256
  ACCESS_TOKEN_EXPIRE_MINUTES=15
  REFRESH_TOKEN_EXPIRE_DAYS=7
  ```

### Dependency Injection Pipeline (`app/api/deps.py`)
1. `get_db()`: Yields active SQLAlchemy session.
2. `get_current_user()`:
   - Extracts Bearer token from `Authorization` header.
   - Decodes and validates JWT signature, expiration, and `type == "access"`.
   - Queries DB to verify the user exists and `is_active is True`.
3. `require_roles(*allowed_roles: str)`:
   - Higher-order FastAPI dependency:
     ```python
     def require_roles(*roles: str):
         def role_checker(current_user: User = Depends(get_current_user)):
             if current_user.role not in roles:
                 raise HTTPException(status_code=403, detail="Insufficient permissions")
             return current_user
         return role_checker
     ```
4. `verify_restaurant_access(restaurant_id: int, current_user: User = Depends(get_current_user))`:
   - Enforces that `current_user.restaurant_id == restaurant_id`.
   - Raises `HTTP 403 Forbidden` if a user attempts to view or mutate another restaurant's data.

---

## 7. Pydantic v2 Schemas

- **`LoginRequest`**:
  - `email`: `EmailStr`
  - `password`: `str` (min length 6)
- **`TokenResponse`**:
  - `access_token`: `str`
  - `refresh_token`: `str`
  - `token_type`: `str = "bearer"`
- **`RefreshTokenRequest`**:
  - `refresh_token`: `str`
- **`UserRead`**:
  - `id`: `int`
  - `restaurant_id`: `int`
  - `email`: `EmailStr`
  - `full_name`: `str`
  - `role`: `str`
  - `phone`: `Optional[str]`
  - `is_active`: `bool`
  - `created_at`: `datetime`
  - *(Never includes `hashed_password`)*

---

## 8. Endpoints Specification

| Method | Endpoint | Auth Required | Request Body | Response (Success) | Error Codes | Description |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `/auth/login` | None | `LoginRequest` | `200 OK` + `TokenResponse` | `400`, `401` | Authenticates email & password, returns access and refresh JWTs |
| `POST` | `/auth/refresh` | None | `RefreshTokenRequest` | `200 OK` + `TokenResponse` | `401` | Validates refresh token and issues a new access token |
| `GET` | `/auth/me` | Bearer Token | None | `200 OK` + `UserRead` | `401` | Returns profile and role of currently authenticated user |

---

## 9. Verification & Testing Plan

### Automated Pytest Suite (`backend/tests/test_auth.py`)
1. **Login Success**: `POST /auth/login` with valid credentials returns 200, valid JWT tokens, and token expiration.
2. **Login Failure**:
   - Non-existent email returns 401 Unauthorized.
   - Incorrect password returns 401 Unauthorized.
   - Inactive user account returns 403 or 401.
3. **Token Validation**:
   - `GET /auth/me` with valid access token returns correct user profile and no password hash.
   - Expired access token returns 401 Unauthorized (`"Token has expired"`).
   - Malformed/tampered JWT returns 401 Unauthorized.
4. **Token Refresh**:
   - `POST /auth/refresh` with valid refresh token returns new access token.
   - Supplying an access token to `/auth/refresh` is rejected (`"Invalid token type"`).
5. **RBAC & Cross-Tenant Access Enforcement**:
   - User with role `waiter` denied access to manager/owner endpoints (`HTTP 403 Forbidden`).
   - User belonging to Restaurant 1 attempting to access Restaurant 2 resources is rejected with `HTTP 403 Forbidden`.

### Verification Commands
```powershell
# 1. Install updated dependencies
pip install -r backend\requirements.txt

# 2. Run Alembic migrations
alembic upgrade head

# 3. Seed demo data
python -m scripts.seed_db

# 4. Run automated test suite
$env:PYTHONPATH = "backend"
pytest backend\tests -v
```

---

## 10. Assumptions & Questions for Approval

1. **Password Hashing Library**: I plan to use `passlib[bcrypt]` and `bcrypt` for password hashing, along with `pyjwt` for token generation. Are you happy with this library selection?
2. **User Email Uniqueness**: The plan enforces email uniqueness per restaurant (`UniqueConstraint("restaurant_id", "email")`), allowing staff to have accounts in multiple restaurants if needed. Let me know if you prefer email to be globally unique across all restaurants.
3. **Database Migration Baseline**: Alembic will generate the clean baseline migration `001_initial_phase2_schema.py` representing all 13 tables. SQLite will be used for execution and testing, maintaining strict compatibility with MySQL 8.

Please review this plan and let me know if you would like any modifications or if I may proceed with the implementation.
