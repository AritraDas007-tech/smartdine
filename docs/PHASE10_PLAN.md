# SmartDine AI — Phase 10 Implementation Plan & Architecture: Analytics Dashboard

**Document Version:** 1.0  
**Status:** Implemented  
**Scope:** Phase 10 Analytics backend APIs (`/analytics/*`), SQLAlchemy aggregate service with 30s TTL caching, CSV/JSON export endpoints, responsive Analytics Dashboard (`frontend/admin/analytics/`), and automated pytest tests.

---

## 1. Overview

Phase 10 delivers a production-ready **Analytics Dashboard** for restaurant `owner` and `manager` roles. It aggregates revenue, order volume, menu item/category performance, payment method distribution, and table utilization using optimized SQLAlchemy aggregate queries with in-memory TTL caching and CSV/JSON export support.

---

## 2. Objectives

1. **KPI Dashboard Summary**: Expose Today's Revenue, Today's Orders, Active Orders, Completed Orders, Cancelled Orders, and Average Order Value.
2. **Flexible Time Filtering**: Support `today`, `yesterday`, `7d`, `30d`, `monthly`, and validated `custom` date ranges (`start_date`..`end_date`).
3. **Deep Operational Analytics**: Provide hourly/daily/status order breakdowns, top/least selling menu items & top categories, Cash/Card/UPI payment mix, and table utilization + average dining duration.
4. **Export Capabilities**: Provide downloadable CSV and JSON analytics reports.
5. **Query Optimization & Caching**: Use SQLAlchemy `GROUP BY` / `SUM` / `COUNT` / `AVG` aggregates and a thread-safe 30-second in-memory TTL cache.
6. **Responsive Frontend**: Build `frontend/admin/analytics/` with KPI cards, visual bar/horizontal charts, and data tables using zero external chart libraries and zero inline CSS/JS.

---

## 3. Folder / File Changes

```text
smartdine/
├── backend/
│   ├── app/
│   │   ├── main.py                              # Registered analytics_router
│   │   ├── schemas/
│   │   │   └── analytics.py                     # AnalyticsPeriod, ExportFormat & response models
│   │   ├── services/
│   │   │   └── analytics_service.py             # SQLAlchemy aggregate queries, TTL cache & CSV export
│   │   └── api/
│   │       └── analytics.py                     # /analytics/* endpoints
│   └── tests/
│       └── test_analytics.py                    # RBAC, tenancy, aggregates, date filters & export tests
├── frontend/
│   └── admin/
│       ├── dashboard.html                       # Added Analytics nav link & card
│       └── analytics/
│           ├── index.html                       # Analytics dashboard layout
│           ├── analytics.css                    # Responsive KPI cards, charts & tables styles
│           └── analytics.js                     # API integration, chart rendering & CSV/JSON export
└── docs/
    └── PHASE10_PLAN.md                          # This Phase 10 documentation
```

---

## 4. API Endpoints

All endpoints require `owner` or `manager` JWT authentication (`require_roles(UserRole.owner, UserRole.manager)`).

| Method | Endpoint | Query Params | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/analytics/dashboard` | — | Today's revenue/orders, active/completed/cancelled counts, AOV. |
| `GET` | `/analytics/revenue` | `period`, `start_date`, `end_date` | Continuous daily revenue & order counts. |
| `GET` | `/analytics/orders` | `period`, `start_date`, `end_date` | Orders by hour (0–23), by day, and by status. |
| `GET` | `/analytics/menu` | `period`, `start_date`, `end_date`, `limit` | Top selling items, least selling items, top categories. |
| `GET` | `/analytics/payments` | `period`, `start_date`, `end_date` | Paid totals & counts across `CASH`, `CARD`, `UPI`. |
| `GET` | `/analytics/tables` | `period`, `start_date`, `end_date` | Table occupancy rate, avg dining time, per-table stats. |
| `GET` | `/analytics/export` | `format=csv\|json`, `period`, `start_date`, `end_date` | Downloadable analytics report. |

---

## 5. Security, RBAC & Performance

- **RBAC**: `owner` and `manager` allowed; `chef`, `waiter`, `cashier` receive `403 Forbidden`; unauthenticated requests receive `401 Unauthorized`.
- **Tenant Isolation**: Every SQL aggregate filters explicitly by `restaurant_id == current_user.restaurant_id`.
- **Performance**: Aggregate `GROUP BY` queries eliminate N+1 loops, and a 30-second TTL cache in `analytics_service.py` avoids repeated database scans.

---

## 6. Testing

Run analytics tests:
```powershell
d:\smartdine\.venv\Scripts\pytest.exe backend/tests/test_analytics.py -v
```
Covered scenarios:
- RBAC enforcement (`owner`, `manager` allowed; `chef`, `waiter`, `cashier` `403`; unauthenticated `401`)
- Dashboard KPIs, 7-day revenue series, 24-hour order distribution, menu performance, payment breakdown, and table utilization
- Period presets (`today`, `yesterday`, `7d`, `30d`, `monthly`) and custom range validation (`400` on missing/inverted dates)
- Multi-tenant isolation
- CSV and JSON export downloads
