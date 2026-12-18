# SmartDine AI — Phase 3 Implementation Plan: Admin Menu & Table Management

**Document Version:** 1.0  
**Status:** Awaiting Approval  
**Scope:** Phase 3 only:
- Backend: Categories CRUD, Menu Items CRUD, Modifiers CRUD, secure image upload (`/backend/uploads`), Tables CRUD, signed QR code generation & regeneration, public table resolver endpoint (`GET /public/resolve-table`), role-based permissions (`owner`/`manager` write, `chef`/`waiter`/`cashier` read-only), multi-tenant scoping, soft deletes, and automated tests.
- Frontend: Plain HTML5/CSS3/vanilla ES6+ JS admin interface (`admin/login.html`, `admin/dashboard.html`, `admin/menu.html`, `admin/tables.html` with printable QR codes layout, enhanced `shared/api.js` with automatic token refresh, `shared/auth.js`, and `shared/utils.js`).  
**Out of scope:** Phase 4 customer menu browsing, cart, order placement, and live status flow.

---

## 1. Files to Create and Modify

```text
smartdine/
├── backend/
│   ├── requirements.txt                       # Add qrcode[pil], pillow, python-multipart
│   ├── uploads/                               # Local storage for menu images (.gitignore keep)
│   ├── migrations/versions/
│   │   └── 002_add_gst_rate_to_menu_items.py  # Add gst_rate to MenuItem table
│   ├── app/
│   │   ├── models/
│   │   │   └── menu.py                        # Add gst_rate: Numeric(5, 2) default 5.00
│   │   ├── core/
│   │   │   ├── config.py                      # Add UPLOAD_DIR, MAX_UPLOAD_SIZE_MB, FRONTEND_BASE_URL
│   │   │   └── qr.py                          # QR generation & token signing/verification logic
│   │   ├── schemas/
│   │   │   ├── category.py                    # CategoryCreate, CategoryUpdate, CategoryRead
│   │   │   ├── menu_item.py                   # MenuItemCreate, MenuItemUpdate, MenuItemRead, Modifier schemas
│   │   │   ├── table.py                       # TableCreate, TableUpdate, TableRead, TableResolveResponse
│   │   │   └── common.py                      # PaginatedResponse[T]
│   │   ├── api/
│   │   │   ├── categories.py                  # /admin/categories CRUD
│   │   │   ├── menu_items.py                  # /admin/menu-items CRUD + modifier endpoints + image upload
│   │   │   ├── tables.py                      # /admin/tables CRUD + /qr download + /regenerate-qr
│   │   │   └── public.py                      # GET /public/resolve-table?t=<signed_token>
│   │   └── main.py                            # Mount /uploads static files, register new routers
│   └── tests/
│       ├── test_categories.py                 # Category CRUD, permissions & tenancy tests
│       ├── test_menu_items.py                 # Menu item CRUD, modifier CRUD, image upload validation
│       └── test_tables_qr.py                  # Table CRUD, QR generation, token tampering, /public/resolve-table
└── frontend/
    ├── shared/
    │   ├── api.js                             # Enhanced Fetch wrapper with automatic 401 token refresh
    │   ├── auth.js                            # Store tokens, get user role, enforce admin auth guard
    │   └── utils.js                           # XSS escaping, toast notifications, loading indicators
    └── admin/
        ├── login.html, login.css, login.js    # Admin login & role redirection
        ├── dashboard.html, dashboard.css, dashboard.js # Admin dashboard overview & navigation
        ├── menu.html, menu.css, menu.js       # Category & Menu item manager + modifiers modal + image preview
        └── tables.html, tables.css, tables.js # Table list, QR view/download, regenerate, print stylesheet
```

---

## 2. Token Signing & QR Code Architecture

### A. Signed QR Code Token Design
Each table QR encodes a customer entry URL using `FRONTEND_BASE_URL` (optional; defaults to same-origin):
```text
/customer/?t=<table_token>
```
(Or `{FRONTEND_BASE_URL}/customer/?t=<table_token>` when `FRONTEND_BASE_URL` is configured in `.env`.)

#### Cryptographic Token Structure:
- Signed using `pyjwt` with `JWT_SECRET_KEY` and algorithm `HS256`.
- **Payload Claims**:
  - `sub`: `"table_qr"`
  - `restaurant_id`: Tenant ID (`int`)
  - `table_id`: Physical table ID (`int`)
  - `qr_version`: Integer or timestamp matching `table.qr_code_token` stored in the database.
  - `iat`: Timestamp issued.
- **Security & Invalidation**:
  - The token is **stateless to decode**, but **statefully validated**: when `/public/resolve-table` decodes the token, it verifies that the `qr_version` inside the token matches `table.qr_code_token` in the database.
  - When the owner clicks **"Regenerate QR Code"**, a new random UUID/timestamp is saved into `table.qr_code_token`. This immediately invalidates previously printed physical QR codes.
  - If a bad actor alters `restaurant_id` or `table_id`, signature verification fails immediately (`400 Bad Request: Invalid or tampered token`).

### B. QR Code PNG Generation
- Uses Python `qrcode` and `Pillow`.
- Generates a high-contrast PNG with error correction level `ERROR_CORRECT_M` (15% redundancy).
- Endpoint `GET /admin/tables/{id}/qr` returns `image/png` with `Content-Disposition: attachment; filename="table_{table_number}_qr.png"` or inline for browser viewing.

---

## 3. Image Upload Pipeline (`/backend/uploads`)

1. **Validation**:
   - `Content-Type` must be one of: `image/jpeg`, `image/png`, `image/webp`.
   - File signature / magic bytes inspected to prevent renamed executables or scripts.
   - Max file size: **2 MB** (2,097,152 bytes).
2. **Storage**:
   - Files renamed to `<uuid4>.<ext>` (never preserves user-supplied filename).
   - Stored in directory: `backend/uploads/`.
3. **Serving**:
   - Mounted in FastAPI via `StaticFiles(directory="backend/uploads")` at URL prefix `/uploads/`.
   - Returned in menu item payload as `image_url: "http://127.0.0.1:8000/uploads/<uuid4>.jpg"`.

---

## 4. API Endpoints Specification

### A. Categories (`/admin/categories`)
*All queries filtered by `restaurant_id = current_user.restaurant_id` and `is_active = True` by default.*

| Method | Endpoint | Allowed Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/admin/categories` | `owner`, `manager`, `chef`, `waiter`, `cashier` | List categories with optional pagination (`page`, `page_size`, `include_inactive=false`). Ordered by `display_order`. |
| `POST` | `/admin/categories` | `owner`, `manager` | Create category. |
| `GET` | `/admin/categories/{id}` | `owner`, `manager`, `chef`, `waiter`, `cashier` | Get single category by ID. |
| `PUT` | `/admin/categories/{id}` | `owner`, `manager` | Update category name, description, display order, or active flag. |
| `DELETE` | `/admin/categories/{id}` | `owner`, `manager` | Soft delete (`is_active = False`). |

#### Example Category Request & Response:
```json
// POST /admin/categories
{
  "name": "Desserts",
  "description": "Sweet treats and ice creams",
  "display_order": 4
}

// Response (201 Created):
{
  "id": 4,
  "restaurant_id": 1,
  "name": "Desserts",
  "description": "Sweet treats and ice creams",
  "display_order": 4,
  "is_active": true,
  "created_at": "2026-11-28T15:00:00Z",
  "updated_at": "2026-11-28T15:00:00Z"
}
```

---

### B. Menu Items & Modifiers (`/admin/menu-items`)

| Method | Endpoint | Allowed Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/admin/menu-items` | All staff roles | List items with filters (`category_id`, `is_available`, `search`, `page`, `page_size`). |
| `POST` | `/admin/menu-items` | `owner`, `manager` | Create menu item. |
| `GET` | `/admin/menu-items/{id}` | All staff roles | Get menu item detail with its modifiers. |
| `PUT` | `/admin/menu-items/{id}` | `owner`, `manager` | Update menu item details, prices, flags, or category. |
| `PATCH` | `/admin/menu-items/{id}/availability` | `owner`, `manager`, `chef` | Quick toggle item availability (`is_available: true/false`). |
| `DELETE` | `/admin/menu-items/{id}` | `owner`, `manager` | Soft delete (`is_active = False`). |
| `POST` | `/admin/menu-items/{id}/image` | `owner`, `manager` | Upload image (multipart/form-data, max 2MB). Returns updated `image_url`. |
| `POST` | `/admin/menu-items/{item_id}/modifiers` | `owner`, `manager` | Add modifier (e.g. group "Cheese", name "Extra Mozzarella", price_delta 40.00). |
| `PUT` | `/admin/modifiers/{modifier_id}` | `owner`, `manager` | Update modifier name, price, availability. |
| `DELETE` | `/admin/modifiers/{modifier_id}` | `owner`, `manager` | Delete modifier. |

#### Example Menu Item Request & Response:
```json
// POST /admin/menu-items
{
  "category_id": 1,
  "name": "Tandoori Soya Chaap",
  "description": "Spiced and marinated soya chunks grilled in tandoor.",
  "price": "220.00",
  "is_veg": true,
  "is_available": true,
  "preparation_time_minutes": 15,
  "gst_rate": "5.00"
}

// Response (201 Created):
{
  "id": 11,
  "restaurant_id": 1,
  "category_id": 1,
  "name": "Tandoori Soya Chaap",
  "description": "Spiced and marinated soya chunks grilled in tandoor.",
  "price": "220.00",
  "is_veg": true,
  "is_available": true,
  "image_url": null,
  "preparation_time_minutes": 15,
  "gst_rate": "5.00",
  "is_active": true,
  "modifiers": []
}
```

---

### C. Tables & QR Management (`/admin/tables`)

| Method | Endpoint | Allowed Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/admin/tables` | All staff roles | List all tables in restaurant (ordered by `table_number`). |
| `POST` | `/admin/tables` | `owner`, `manager` | Create table (auto-generates signed QR token). |
| `GET` | `/admin/tables/{id}` | All staff roles | Get table details including `qr_code_url` and `qr_download_url`. |
| `PUT` | `/admin/tables/{id}` | `owner`, `manager` | Update table number, capacity, status, active flag. |
| `DELETE` | `/admin/tables/{id}` | `owner`, `manager` | Soft delete table (`is_active = False`). |
| `GET` | `/admin/tables/{id}/qr` | All staff roles | Generate and stream table QR code as PNG image. |
| `POST` | `/admin/tables/{id}/regenerate-qr` | `owner`, `manager` | Invalidates old token, generates fresh token & QR code. |

#### Example Table Response:
```json
// GET /admin/tables/1
{
  "id": 1,
  "restaurant_id": 1,
  "table_number": "T1",
  "capacity": 4,
  "status": "available",
  "is_active": true,
  "qr_token": "eyJhbGciOiJIUzI1NiIsIn...",
  "qr_customer_url": "http://localhost:8080/customer/index.html?t=eyJhbGciOiJIUzI1NiIsIn...",
  "qr_download_url": "/admin/tables/1/qr"
}
```

---

### D. Public Table Resolver Endpoint (`/public/resolve-table`)
*No authorization header required. Called by customer entry page upon scanning QR code.*

- **URL**: `GET /public/resolve-table?t=<signed_token>`
- **Logic**:
  1. Decodes JWT token using `JWT_SECRET_KEY`. If tampered or malformed, returns `400 Bad Request`.
  2. Extracts `restaurant_id`, `table_id`, and `qr_version`.
  3. Queries DB for table and restaurant.
  4. Verifies `table.is_active is True`, `restaurant.is_active is True`, and `table.qr_code_token == qr_version`.
  5. If token version does not match (due to regeneration), returns `410 Gone` ("This QR code is no longer valid. Please ask staff for an updated QR.").
- **Response (200 OK)**:
  ```json
  {
    "is_valid": true,
    "restaurant_id": 1,
    "restaurant_name": "Spice Garden Kitchen",
    "table_id": 1,
    "table_number": "T1",
    "capacity": 4
  }
  ```

---

## 5. Frontend Admin Implementation Details

### A. `frontend/shared/api.js` (Automatic Token Refresh)
Enhanced `apiRequest()` wrapper:
- Tracks access token in memory/localStorage.
- If an API request returns `401 Unauthorized` and `refresh_token` exists:
  1. Intercepts error before passing to caller.
  2. Calls `POST /auth/refresh` with stored refresh token.
  3. If refresh succeeds: updates access token and retries the original failed request seamlessly.
  4. If refresh fails: calls `auth.logout()` and redirects to `admin/login.html`.

### B. Admin Pages
1. **`admin/login.html`**:
   - Clean card layout with inputs for email and password.
   - Calls `POST /auth/login`. On success, stores tokens, inspects `user.role`:
     - `owner` / `manager`: redirects to `dashboard.html`.
     - `chef`: redirects to `/kitchen/index.html`.
     - `waiter`: redirects to `/waiter/index.html`.
     - `cashier`: redirects to `/admin/orders.html`.
2. **`admin/dashboard.html`**:
   - Top navigation bar showing current restaurant name, user full name, role badge, and "Logout" button.
   - Quick action cards linking to Menu Management (`menu.html`), Table Management (`tables.html`), Orders (`orders.html` - placeholder), and Analytics.
3. **`admin/menu.html`**:
   - Two-pane or tabbed layout:
     - **Categories Panel**: Add/edit category modal, reorder display order, delete button.
     - **Menu Items Table**: Filter by category, veg/non-veg indicator pill, price, quick toggle switch for availability (`PATCH /availability`), "Edit" button, and "Upload Image" with live image thumbnail preview.
     - **Modifiers Drawer/Modal**: View and add add-ons/variations for selected item.
4. **`admin/tables.html`**:
   - Table grid showing table number, capacity, status badge, QR thumbnail, "Download PNG", and "Regenerate Token" buttons.
   - "Add Table" modal.
   - **"Print All QR Codes" Mode (`@media print`)**:
     - Dedicated CSS print layout that renders elegant table tents/cards (Restaurant Name, Table Number, QR code image, and "Scan to Order" instructions) formatted 4-per-page for crisp, print-ready output without UI clutter.

---

## 6. Verification and Test Plan

### A. Pytest Backend Suite (`backend/tests/`)
1. **`test_categories.py`**:
   - Owner/Manager can create, list, update, and soft-delete categories.
   - Waiter role denied category mutation (`403 Forbidden`).
   - Cross-restaurant category isolation verified.
2. **`test_menu_items.py`**:
   - Menu item creation with Decimal price, veg/non-veg flag, prep time, and `gst_rate`.
   - Modifiers creation, updating, and pricing.
   - Chef can toggle item availability (`is_available`), but cannot delete item.
   - Image upload: valid PNG/JPG accepted (max 2MB), oversized (>2MB) and invalid mime types rejected (`400/413`).
3. **`test_tables_qr.py`**:
   - Table creation auto-generates signed token.
   - `GET /admin/tables/{id}/qr` streams PNG image.
   - `POST /admin/tables/{id}/regenerate-qr` creates new token and invalidates old token.
   - `GET /public/resolve-table`:
     - Valid token returns restaurant name and table number (`200 OK`).
     - Tampered signature returns `400 Bad Request`.
     - Old invalidated token returns `410 Gone`.

### B. Frontend Verification
1. Open `http://localhost:8080/admin/login.html`, log in as `owner@spicegarden.com` / `Password123!`.
2. Verify redirection to `dashboard.html`.
3. Open `menu.html`, create a new item ("Tandoori Chaap"), upload an image, toggle availability, add a modifier ("Extra Dip").
4. Open `tables.html`, inspect table QR codes, click "Download QR", test the printable layout view.
5. In browser, navigate to the generated customer QR link (`http://localhost:8080/customer/index.html?t=<token>`) and confirm the public resolver fetches table & restaurant data.

---

## 7. Assumptions & Questions for Approval

1. **GST Rate on Menu Items**: In Phase 2, `MenuItem` had no `gst_rate` column (it was on `Invoice`). I will add a migration `002_add_gst_rate_to_menu_items.py` adding `gst_rate: Numeric(5, 2)` (default 5.00) to `menu_items`. Please confirm this matches your expectations.
2. **QR Code Styling**: QR codes will be standard black/white high-resolution PNGs with table label text.
3. **Image Storage**: Images will be saved locally in `backend/uploads` with random UUID filenames, and served via FastAPI `StaticFiles` at `/uploads/<filename>`.

Please review this plan and let me know your approval or any adjustments before I start implementing.
