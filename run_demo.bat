@echo off
rem Start the SupportGuard demo. Double-click this file, then open http://localhost:8000
rem Close the window (or press Ctrl+C) to stop it.
cd /d "%~dp0"
set WEBHOOK_SECRET=demo-secret
if not exist supportguard.db .venv\Scripts\python scripts\seed_db.py
echo.
echo Open http://localhost:8000 in your browser.
echo.
.venv\Scripts\python -m uvicorn app.main:app
