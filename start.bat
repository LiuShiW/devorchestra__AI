@echo off
rem One-click start for DevOrchestra on Windows.
rem Creates the Python environment and installs dependencies on first run,
rem then starts the backend (http://localhost:8000) and frontend (http://localhost:5173)
rem in two minimized windows. Close those two windows to stop the services.
setlocal
cd /d "%~dp0"
where python >nul 2>nul || (echo [ERROR] Python was not found in PATH. Install Python 3.11+ and run again. & pause & exit /b 1)
where npm >nul 2>nul || (echo [ERROR] npm was not found in PATH. Install Node.js 18+ and run again. & pause & exit /b 1)

echo [1/5] Checking ports 8000 and 5173 ...
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul && (echo [ERROR] Port 8000 is already in use. Close the program using it and run again. & pause & exit /b 1)
netstat -ano | findstr /r /c:":5173 .*LISTENING" >nul && (echo [ERROR] Port 5173 is already in use. Close the program using it and run again. & pause & exit /b 1)

echo [2/5] Preparing backend environment ...
pushd backend
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || (popd & echo [ERROR] Could not create the Python environment. & pause & exit /b 1)
    ".venv\Scripts\python.exe" -m pip install -q --upgrade pip
)
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, langgraph, alembic" >nul 2>nul || ".venv\Scripts\python.exe" -m pip install -q -e . || (popd & echo [ERROR] Installing backend dependencies failed. Check the network and run again. & pause & exit /b 1)
echo [3/5] Creating / upgrading database tables ...
".venv\Scripts\python.exe" -m app.init_db || (popd & echo [ERROR] Database initialisation failed. & pause & exit /b 1)
popd

echo [4/5] Preparing frontend dependencies ...
pushd frontend
if not exist "node_modules\.bin\vite.cmd" (
    call npm install --no-audit --no-fund || (popd & echo [ERROR] Installing frontend dependencies failed. Check the network and run again. & pause & exit /b 1)
)
popd

echo [5/5] Starting services ...
start "DevOrchestra backend" /min cmd /c "cd /d "%~dp0backend" && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
start "DevOrchestra frontend" /min cmd /c "cd /d "%~dp0frontend" && npx vite --host 127.0.0.1 --port 5173"

echo.
echo DevOrchestra is starting.
echo   Frontend: http://localhost:5173   (opens in your browser in a few seconds)
echo   Backend API docs: http://localhost:8000/docs
echo Close the two minimized windows to stop the services.
echo If the page does not load at first, wait a few seconds and refresh.
timeout /t 6 /nobreak >nul
start "" http://localhost:5173
exit /b 0
