# SmartDine AI — QR `APP_BASE_URL` & Mobile Connectivity Report

## 1. What Was Changed

### Configuration & QR URL Generation
- **[.env](file:///d:/smartdine/.env)**: Replaced `FRONTEND_BASE_URL` with `APP_BASE_URL` so changing a single variable in `.env` updates all generated QR URLs.
- **[backend/app/core/config.py](file:///d:/smartdine/backend/app/core/config.py)**:
  - Set `BACKEND_HOST` default to `"0.0.0.0"` so FastAPI listens on all network interfaces (reachable from mobile devices on the same LAN/Wi-Fi).
  - Added `APP_BASE_URL: str = ""` (keeping `FRONTEND_BASE_URL: str = ""` as a backward-compatible fallback).
- **[backend/app/core/qr.py](file:///d:/smartdine/backend/app/core/qr.py)**:
  - Updated `build_customer_table_url()` to always read `settings.APP_BASE_URL` (with `FRONTEND_BASE_URL` and `request_base_url` fallbacks) and build `{APP_BASE_URL}/customer/?t=<table_token>`.
  - Added debug logging: `Generating QR using APP_BASE_URL=<value>`.
  - Fixed static type-checking on `generate_qr_code_png_bytes()` by importing `PilImage` from `qrcode.image.pil` and passing `image_factory=PilImage` to `qr.make_image()`.
- **[backend/app/api/tables.py](file:///d:/smartdine/backend/app/api/tables.py)**:
  - Passed `request.base_url` into `enrich_table_read()` across `list_tables`, `create_table`, `get_table`, `update_table`, `download_table_qr`, and `regenerate_table_qr`.
- **[backend/app/main.py](file:///d:/smartdine/backend/app/main.py)**:
  - Updated CORS configuration to include `settings.APP_BASE_URL` (and `FRONTEND_BASE_URL` fallback) alongside the development LAN regex.

### Frontend & Launcher
- **[frontend/shared/api.js](file:///d:/smartdine/frontend/shared/api.js)**: Set `API_BASE_URL = window.location.origin` so all API requests use the current origin dynamically.
- **[run_smartdine.bat](file:///d:/smartdine/run_smartdine.bat)**: Removed the hardcoded LAN IP echo and updated it to read `APP_BASE_URL` directly from `.env`.
- **[RUNNING.md](file:///d:/smartdine/RUNNING.md)**: Updated `uvicorn` commands to include `--host 0.0.0.0 --port 8000`.

### Database Cleanup & Tests
- **[smartdine.db](file:///d:/smartdine/smartdine.db)**:
  - Rotated `qr_code_token` across all existing `tables` rows to invalidate previously generated QR codes.
  - Deactivated (`is_active = 0`) 178 leftover `P_*` and `T_*` automated test tables so `admin/tables.html` only displays real tables.
- **[backend/tests/test_health.py](file:///d:/smartdine/backend/tests/test_health.py)** & **[backend/tests/test_public_sessions.py](file:///d:/smartdine/backend/tests/test_public_sessions.py)**:
  - Added static asset coverage for customer pages and unit tests for `APP_BASE_URL` QR URL generation.
  - Updated order total tests to query an active, available menu item dynamically.

---

## 2. Why Your Mobile Browser Still Hung (Checklist)

In your screenshot, the phone browser was stuck loading `192.168.137.217:8000/cu...`:

1. **IP Mismatch**: `ipconfig` on your laptop showed your current Wi-Fi IPv4 is **`192.168.1.13`**, whereas the scanned QR still pointed to **`192.168.137.217`** (an older hotspot IP).
2. **Windows Firewall Blocking Port `8000`**: No inbound firewall allow rule exists for TCP port `8000` on your laptop, so Windows Defender Firewall silently drops incoming phone requests on the same Wi-Fi.
3. **`.env` Requires Full Restart**: Uvicorn's `--reload` only watches `.py` files, not `.env`. After editing `APP_BASE_URL` in `.env`, you must stop (`Ctrl+C`) and re-run `run_smartdine.bat`.

---

## 3. Steps to Make Mobile QR Work Right Now

1. **Allow Port 8000 in Windows Firewall** (run **once** in Command Prompt or PowerShell **as Administrator**):
   ```bat
   netsh advfirewall firewall add rule name="SmartDine Port 8000" dir=in action=allow protocol=TCP localport=8000
   ```
2. **Confirm `.env` matches your laptop IP** (`APP_BASE_URL=http://192.168.1.13:8000` is already set in [.env](file:///d:/smartdine/.env)).
3. **Restart the server** from `d:\smartdine`:
   ```bat
   .\run_smartdine.bat
   ```
4. **Verify from your phone's browser first** by opening `http://192.168.1.13:8000/health` — it should return `{"status":"ok",...}`.
5. **Open Admin Tables** (`http://127.0.0.1:8000/admin/tables.html`), refresh the page (or click **Regenerate**), and scan the QR code with your phone.

---

## 4. Verification Results

- `pytest backend/tests -q`: **128 passed** (3 deprecation warnings).
- `pytest backend/tests/test_tables_qr.py backend/tests/test_health.py -q` (after `PilImage` fix): **7 passed**.
