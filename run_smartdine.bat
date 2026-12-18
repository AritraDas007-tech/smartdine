@echo off
cd /d "%~dp0"
echo ============================================
echo   Starting SmartDine AI (Backend + Frontend)
echo ============================================
echo.
echo   Local URL:   http://127.0.0.1:8000
echo   Mobile URL:  http://192.168.1.9:8000
echo   API Docs:    http://127.0.0.1:8000/docs
echo.
echo   Press Ctrl+C to stop the server.
echo ============================================
echo.
"%~dp0.venv\Scripts\uvicorn.exe" app.main:app --app-dir "%~dp0backend" --host 0.0.0.0 --port 8000 --reload
