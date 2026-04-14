# PowerShell script to start multiple uvicorn instances for load balancing
# Usage: .\run-multi-instance.ps1

Write-Host "╔═════════════════════════════════════════════════════╗" -ForegroundColor Green
Write-Host "║  WebSocket Service - Multi-Instance Load Balancer  ║" -ForegroundColor Green
Write-Host "╚═════════════════════════════════════════════════════╝" -ForegroundColor Green

# Check if virtual environment is activated
if (-not $env:VIRTUAL_ENV) {
    Write-Host "⚠️  Virtual environment not activated!" -ForegroundColor Yellow
    Write-Host "Activate with: .\.venv\Scripts\Activate.ps1" -ForegroundColor Gray
    exit 1
}

Write-Host "`n📦 Starting 4 uvicorn instances..." -ForegroundColor Cyan

# Array of ports
$ports = @(8000, 8001, 8002, 8003)

# Start each instance in a new terminal window
foreach ($port in $ports) {
    Write-Host "Starting instance on port $port..." -ForegroundColor Yellow
    
    # Create a new PowerShell process with proper module path
    Start-Process powershell.exe -ArgumentList "-NoExit", "-Command", "cd '$PWD'; python -m uvicorn app.main:app --host 0.0.0.0 --port $port" -WindowStyle Normal
    
    Start-Sleep -Milliseconds 500
}

Write-Host "`n✅ All instances started!" -ForegroundColor Green
Write-Host "`nAccess via nginx load balancer: http://127.0.0.1" -ForegroundColor Cyan
Write-Host "Instance 1: http://127.0.0.1:8000" -ForegroundColor Gray
Write-Host "Instance 2: http://127.0.0.1:8001" -ForegroundColor Gray
Write-Host "Instance 3: http://127.0.0.1:8002" -ForegroundColor Gray
Write-Host "Instance 4: http://127.0.0.1:8003" -ForegroundColor Gray
Write-Host "`n⚠️  You need nginx running on Windows to load balance!" -ForegroundColor Yellow
Write-Host "(Use docker-compose.yml with Docker Desktop, or install nginx separately)" -ForegroundColor Yellow
