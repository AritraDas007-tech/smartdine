@echo off
cd /d "%~dp0"
echo ============================================
echo   Starting SmartDine AI (Backend + Frontend)
echo ============================================
echo.
set "MOBILE_URL="
for /f "delims=" %%U in ('"%~dp0.venv\Scripts\python.exe" -c "import sys; sys.path.insert(0, 'backend'); from app.core.config import get_app_base_url; print(get_app_base_url())"') do set "MOBILE_URL=%%U"
echo   Local URL:   http://127.0.0.1:8000
if defined MOBILE_URL echo   Mobile URL:  %MOBILE_URL%
echo   API Docs:    http://127.0.0.1:8000/docs
echo.
echo   Press Ctrl+C to stop the server.
echo ============================================
echo.
"%~dp0.venv\Scripts\uvicorn.exe" app.main:app --app-dir "%~dp0backend" --host 0.0.0.0 --port 8000 --reload
