# Load Balancing Setup Guide

This guide explains how to set up nginx load balancing for your WebSocket service.

## Architecture Overview

```
Client Requests
        ↓
    nginx (port 80)
    Load Balancer
        ↙ ↓ ↘ ↘
    8000 8001 8002 8003
    (Uvicorn Instances)
        ↓  ↓  ↓  ↓
    PostgreSQL + Redis (Shared)
```

---

## Option 1: Docker Compose (Recommended for Production)

### Prerequisites
- Docker Desktop installed and running
- All services managed together

### Setup

1. **Build and start everything:**
```bash
docker-compose up -d
```

2. **Verify services are running:**
```bash
docker ps
```

You should see:
- `websocket_postgres` (PostgreSQL)
- `websocket_redis` (Redis)
- `websocket_app_8000`, `websocket_app_8001`, `websocket_app_8002`, `websocket_app_8003`
- `websocket_nginx` (Load Balancer)

3. **Access the service:**
- **Load Balancer (nginx):** http://localhost
- **Direct Instances:**
  - http://localhost:8000
  - http://localhost:8001
  - http://localhost:8002
  - http://localhost:8003

4. **View logs:**
```bash
docker-compose logs -f              # All services
docker-compose logs -f app_8000     # Specific instance
```

5. **Stop everything:**
```bash
docker-compose down
```

### Scale to more instances

Edit `docker-compose.yml` and add more services:

```yaml
app_8004:
  build:
    context: .
    dockerfile: Dockerfile
  container_name: websocket_app_8004
  environment:
    DATABASE_URL: postgresql+asyncpg://websocket_user:websocket_pass@postgres:5432/websocket_chat
    REDIS_URL: redis://redis:6379/0
    SECRET_KEY: your-secret-key-change-in-production
    ENVIRONMENT: development
  ports:
    - "8004:8004"
  depends_on:
    postgres:
      condition: service_healthy
    redis:
      condition: service_healthy
  command: uvicorn app.main:app --host 0.0.0.0 --port 8004
  restart: unless-stopped
```

Then update `nginx.conf` upstream:
```nginx
upstream websocket_backend {
    least_conn;
    server 127.0.0.1:8000;
    server 127.0.0.1:8001;
    server 127.0.0.1:8002;
    server 127.0.0.1:8003;
    server 127.0.0.1:8004;  # New instance
    keepalive 32;
}
```

Restart nginx:
```bash
docker-compose restart nginx
```

---

## Option 2: Local Development (Windows - Multiple Terminal Windows)

### Prerequisites
- `.venv` virtual environment created
- Python 3.12+
- Redis running (required for cross-instance communication)
- PostgreSQL running

### Setup

1. **Install nginx on Windows** (if not using Docker):

#### Option A: Using Chocolatey (easiest)
```powershell
choco install nginx
```

#### Option B: Manual installation
1. Download from: https://nginx.org/en/download.html
2. Extract to `C:\nginx`
3. Add to PATH: `C:\nginx\sbin`

2. **Replace nginx config:**
```powershell
# Copy your nginx.conf to nginx installation
Copy-Item nginx.conf "C:\nginx\conf\nginx.conf" -Force
```

3. **Start nginx:**
```powershell
nginx
# Or
start nginx
```

4. **Start multiple uvicorn instances:**

Using PowerShell:
```powershell
.\run-multi-instance.ps1
```

Or manually (in separate terminal windows):
```powershell
# Terminal 1
uvicorn app.main:app --host 0.0.0.0 --port 8000

# Terminal 2
uvicorn app.main:app --host 0.0.0.0 --port 8001

# Terminal 3
uvicorn app.main:app --host 0.0.0.0 --port 8002

# Terminal 4
uvicorn app.main:app --host 0.0.0.0 --port 8003
```

5. **Verify nginx is working:**
```powershell
netstat -ano | findstr :80
```

6. **Test load balancing:**
```powershell
Invoke-WebRequest http://127.0.0.1
```

### Stopping nginx

```powershell
nginx -s quit
# Or
Stop-Process -Name nginx
```

---

## Load Balancing Algorithm

The nginx config uses **`least_conn`** (least connections) strategy:

```nginx
upstream websocket_backend {
    least_conn;
    server 127.0.0.1:8000;
    server 127.0.0.1:8001;
    server 127.0.0.1:8002;
    server 127.0.0.1:8003;
    keepalive 32;
}
```

**Why `least_conn`?**
- WebSocket connections are long-lived
- Distributes new connections to servers with fewest active connections
- Better than round-robin for uneven connection durations

### Alternative strategies:

1. **Round Robin** (default):
```nginx
upstream websocket_backend {
    server 127.0.0.1:8000;
    server 127.0.0.1:8001;
    server 127.0.0.1:8002;
    server 127.0.0.1:8003;
}
```

2. **IP Hash** (sticky sessions - NOT recommended for WebSocket):
```nginx
upstream websocket_backend {
    ip_hash;
    server 127.0.0.1:8000;
    server 127.0.0.1:8001;
    server 127.0.0.1:8002;
    server 127.0.0.1:8003;
}
```

---

## Monitoring

### Check nginx status:

```bash
# Windows
tasklist | findstr nginx

# Linux/Mac
ps aux | grep nginx
```

### Check uvicorn instances:

```bash
# Windows - all instances on ports 8000-8003
netstat -ano | findstr :800[0-3]

# Linux/Mac
netstat -tlnp | grep :800[0-3]
# or
lsof -i :8000-8003
```

### View nginx configuration:

```bash
nginx -T
```

### Reload nginx config (without downtime):

```bash
# Windows/Linux
nginx -s reload
```

---

## Troubleshooting

### Problem: "Address already in use"

**Solution:** Kill the process on that port:
```powershell
# Windows
netstat -ano | findstr :8000
taskkill /PID <PID> /F

# Linux/Mac
lsof -i :8000
kill -9 <PID>
```

### Problem: nginx not connecting to backends

**Check:**
1. Uvicorn instances are running: `netstat -ano | findstr :800[0-3]`
2. nginx config is correct: `nginx -T`
3. Port 80 is not already in use: `netstat -ano | findstr :80`

### Problem: WebSocket connections failing

**Check:**
1. Firewall allows port 80
2. Redis is running
3. PostgreSQL is accessible
4. All instances can reach Redis and PostgreSQL

### Problem: Some instances never receive traffic

**Check:**
1. All instances are actually running
2. nginx config lists all ports
3. Watch the error log:
```bash
# Docker
docker-compose logs nginx

# Local
tail -f C:\nginx\logs\error.log  # Windows
tail -f /var/log/nginx/error.log  # Linux
```

---

## Performance Tips

1. **Increase keepalive connections** (nginx.conf):
```nginx
keepalive 64;  # More connections cached
```

2. **Tune TCP settings** (Production only):
```nginx
upstream websocket_backend {
    server 127.0.0.1:8000;
    server 127.0.0.1:8001;
    server 127.0.0.1:8002;
    server 127.0.0.1:8003;
    keepalive 64;
}
```

3. **Enable compression for non-WebSocket endpoints**:
```nginx
gzip on;
gzip_types text/plain application/json;
gzip_min_length 1000;
```

4. **Adjust timeouts appropriately**:
```nginx
proxy_read_timeout 7d;      # For long-lived WebSocket connections
proxy_connect_timeout 7d;
proxy_send_timeout 7d;
```

---

## Production Checklist

- [ ] Replace `SECRET_KEY` in docker-compose.yml or .env
- [ ] Use HTTPS (enable the SSL section in nginx.conf)
- [ ] Set `ENVIRONMENT: production` in all instances
- [ ] Configure real database credentials
- [ ] Set up monitoring/alerting
- [ ] Configure log rotation
- [ ] Test failover (kill one instance, verify load balancing)
- [ ] Load test the system
- [ ] Set up automated backups for PostgreSQL

---

## References

- [Nginx Upstream Documentation](http://nginx.org/en/docs/http/ngx_http_upstream_module.html)
- [Nginx WebSocket Support](https://nginx.org/en/docs/http/websocket.html)
- [Docker Compose Documentation](https://docs.docker.com/compose/)
