# Quick Start: Load Balancing Setup

## For Windows with Docker Desktop (Easiest)

1. **Ensure Docker Desktop is running**

2. **Start everything:**
```bash
docker-compose up -d
```

3. **Access:**
- Frontend: Open `frontend/index.html` in browser
- Update `frontend/index.html` config if needed:
```javascript
const CFG = {
  BASE_URL: 'http://localhost/api/v1',  // Use nginx port 80
  WS_URL:   'ws://localhost/api/v1/ws',
};
```

4. **View logs:**
```bash
docker-compose logs -f
```

5. **Stop:**
```bash
docker-compose down
```

---

## For Windows with Local Uvicorn + Nginx

### Prerequisites:
- Nginx installed ([download](https://nginx.org/en/download.html) or `choco install nginx`)
- PostgreSQL running
- Redis running
- Virtual environment activated

### Setup:

1. **Copy nginx config:**
```powershell
Copy-Item nginx.conf "C:\nginx\conf\nginx.conf" -Force
```

2. **Start nginx:**
```powershell
nginx
```

3. **Start uvicorn instances** (in separate terminals):
```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
uvicorn app.main:app --host 0.0.0.0 --port 8001
uvicorn app.main:app --host 0.0.0.0 --port 8002
uvicorn app.main:app --host 0.0.0.0 --port 8003
```

Or use the script:
```powershell
.\run-multi-instance.ps1
```

4. **Test:**
```powershell
curl http://127.0.0.1/api/v1/auth/health
# or
Invoke-WebRequest http://127.0.0.1
```

5. **Update frontend:**
```javascript
const CFG = {
  BASE_URL: 'http://localhost/api/v1',
  WS_URL:   'ws://localhost/api/v1/ws',
};
```

---

## Key Files Created

| File | Purpose |
|------|---------|
| `nginx.conf` | Nginx configuration with 4 upstream servers |
| `docker-compose.yml` | Complete Docker setup (DB, Redis, Nginx, 4 App instances) |
| `Dockerfile` | Application container image |
| `run-multi-instance.ps1` | PowerShell script to start 4 instances on Windows |
| `run-multi-instance.bat` | Batch script for cmd.exe users |
| `LOAD_BALANCING.md` | Detailed guide (see for troubleshooting, scaling, monitoring) |

---

## Verify Load Balancing is Working

### Test with each instance:
```bash
# Nginx (load balanced)
curl http://127.0.0.1/api/v1/auth/health

# Direct instances
curl http://127.0.0.1:8000/api/v1/auth/health
curl http://127.0.0.1:8001/api/v1/auth/health
curl http://127.0.0.1:8002/api/v1/auth/health
curl http://127.0.0.1:8003/api/v1/auth/health
```

### Test WebSocket through load balancer:
```javascript
// In browser console
const ws = new WebSocket('ws://127.0.0.1/api/v1/ws?token=YOUR_TOKEN');
ws.onopen = () => console.log('Connected via LB');
```

---

## Common Commands

| Task | Command |
|------|---------|
| Start all (Docker) | `docker-compose up -d` |
| Stop all (Docker) | `docker-compose down` |
| View logs (Docker) | `docker-compose logs -f` |
| Start nginx (local) | `nginx` |
| Reload nginx | `nginx -s reload` |
| Stop nginx | `nginx -s quit` |
| Check nginx config | `nginx -T` |
| List running services | `docker ps` |
| Restart one instance | `docker-compose restart app_8000` |

---

## Performance Tuning

### Add more instances:

1. **Edit `docker-compose.yml`** - duplicate `app_8003` service to `app_8004`, `app_8005`, etc.

2. **Edit `nginx.conf`** - add servers to upstream:
```nginx
upstream websocket_backend {
    server 127.0.0.1:8004;
    server 127.0.0.1:8005;
    # ...
}
```

3. **Reload nginx:**
```bash
docker-compose restart nginx
# or
nginx -s reload
```

---

## Troubleshooting

**Nginx won't start:**
```bash
# Check if port 80 is already in use
netstat -ano | findstr :80
# Kill process if needed
taskkill /PID <PID> /F
```

**WebSocket won't connect:**
- Check all instances are running: `docker ps`
- Check firewall allows port 80
- Check WebSocket is using `ws://` not `http://`
- Check token is valid (not expired)

**Instances not load balancing:**
```bash
# Restart nginx to reload config
nginx -s reload
# Or restart all Docker services
docker-compose restart
```

**See detailed Guide:**
Read [LOAD_BALANCING.md](./LOAD_BALANCING.md) for comprehensive troubleshooting and advanced configuration.

---

## What's Different Now

✅ **Before:** Single uvicorn instance on port 8000  
✅ **Now:** 4 uvicorn instances + nginx load balancer distributing traffic  
✅ **Benefit:** Can handle 4x more concurrent connections, automatic failover

All instances share the same:
- PostgreSQL database
- Redis Pub/Sub (for cross-instance communication)
- JWT secret

This means users can seamlessly move between instances without re-authenticating!
