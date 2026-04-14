@echo off
REM Batch script to start multiple uvicorn instances for load balancing
REM Usage: run-multi-instance.bat

echo.
echo ======================================================
echo   WebSocket Service - Multi-Instance Load Balancer
echo ======================================================
echo.

REM Check if virtual environment is activated
if not defined VIRTUAL_ENV (
    echo Warning: Virtual environment not activated!
    echo Activate with: .venv\Scripts\activate.bat
    pause
    exit /b 1
)

echo Starting 4 uvicorn instances...
echo.

REM Start instance on port 8000
echo Starting instance on port 8000...
start "WebSocket Instance 8000" cmd /k python -m uvicorn main:app --host 0.0.0.0 --port 8000
timeout /t 1 /nobreak

REM Start instance on port 8001
echo Starting instance on port 8001...
start "WebSocket Instance 8001" cmd /k python -m uvicorn main:app --host 0.0.0.0 --port 8001
timeout /t 1 /nobreak

REM Start instance on port 8002
echo Starting instance on port 8002...
start "WebSocket Instance 8002" cmd /k python -m uvicorn main:app --host 0.0.0.0 --port 8002
timeout /t 1 /nobreak

REM Start instance on port 8003
echo Starting instance on port 8003...
start "WebSocket Instance 8003" cmd /k python -m uvicorn main:app --host 0.0.0.0 --port 8003

echo.
echo ======================================================
echo All instances started!
echo.
echo Access via nginx load balancer: http://127.0.0.1
echo Instance 1: http://127.0.0.1:8000
echo Instance 2: http://127.0.0.1:8001
echo Instance 3: http://127.0.0.1:8002
echo Instance 4: http://127.0.0.1:8003
echo.
echo WARNING: You need nginx running on Windows to load balance!
echo Use docker-compose.yml with Docker Desktop, or install nginx separately
echo ======================================================
echo.
pause
