@echo off
title SocialSync - Production server
REM Builds the web app (first time / after updates) and serves app + API on one port with Waitress.
REM Requires backend\.env with DEBUG=False and a real SECRET_KEY (see .env.example).
cd /d "%~dp0"

if not exist backend\.env (
    echo [ERROR] backend\.env not found. Copy .env.example to backend\.env and fill it in.
    pause & exit /b 1
)

set VENV=venv
if not exist %VENV%\Scripts\activate.bat (
    echo [SETUP] Creating Python virtual environment...
    python -m venv %VENV% || (echo [ERROR] Python 3.12+ is required. & pause & exit /b 1)
)
call %VENV%\Scripts\activate.bat
pip install -q -r backend\requirements.txt || (echo [ERROR] pip install failed. & pause & exit /b 1)

if not exist frontend\dist\index.html (
    echo [SETUP] Building the web app...
    pushd frontend
    call npm ci || (popd & echo [ERROR] npm ci failed. & pause & exit /b 1)
    call npm run build || (popd & echo [ERROR] npm run build failed. & pause & exit /b 1)
    popd
)

pushd backend
python manage.py migrate --noinput || (popd & echo [ERROR] Database migration failed - is PostgreSQL running? & pause & exit /b 1)
python manage.py collectstatic --noinput -v 0
echo.
echo ========================================================
echo   SocialSync is running:  http://localhost:8000
echo   Scheduled posts publish automatically while this window is open.
echo   Press Ctrl+C to stop.
echo ========================================================
waitress-serve --host=0.0.0.0 --port=8000 --threads=8 config.wsgi:application
popd
pause
