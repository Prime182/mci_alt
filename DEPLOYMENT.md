# Production Deployment Guide

## Problem: Browser Auth Doesn't Work in Headless Environments

Your script uses Google OAuth which requires a browser. In production (cloud servers, Docker, CI/CD, serverless), there's no browser available. The solution is to **pre-authenticate locally** and **cache the credentials** for deployment.

---

## Deployment Workflow

### Phase 1: Local Authentication (One-Time Setup)

On your **local machine (with a display)**:

```bash
# Clone/setup the project
git clone <repo>
cd project_mci_alt

# Install dependencies
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
pip install mcp

# Authenticate
python setup_auth.py
# ✅ Complete Google OAuth in the browser that opens
```

**What happens:**
- NotebookLM MCP creates a Chrome profile
- Tokens are saved to `~/.local/share/notebooklm-mcp/`
- These tokens persist and can be reused

### Phase 2: Package Credentials

```bash
# Package the cached credentials
cd ~
tar -czf notebooklm-cache.tar.gz .local/share/notebooklm-mcp/

# Move to your project for deployment
cp notebooklm-cache.tar.gz /path/to/project_mci_alt/

# Or upload to cloud storage
aws s3 cp notebooklm-cache.tar.gz s3://your-bucket/
```

### Phase 3: Deploy to Production

#### Option A: Direct Server Deployment

```bash
#!/bin/bash
# deployment_script.sh

cd /var/app/project_mci_alt

# Restore cached auth
tar -xzf notebooklm-cache.tar.gz -C ~

# Install dependencies
pip install -r requirements.txt

# Run digest
python Notebooklm_news_digest.py --config config.json --skip-email
```

#### Option B: Docker Deployment

```dockerfile
FROM python:3.10-slim

WORKDIR /app

# Copy project files
COPY . .

# Install system dependencies (only needed for first-time auth, not for runtime)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy pre-cached credentials from local machine
# (you build this image locally after running setup_auth.py)
COPY notebooklm-cache.tar.gz .
RUN tar -xzf notebooklm-cache.tar.gz -C ~ && rm notebooklm-cache.tar.gz

# Set to skip browser auth (already cached)
ENV SKIP_BROWSER_AUTH=true

# Run daily at 10 AM
RUN apt-get update && apt-get install -y --no-install-recommends cron
COPY cron-schedule.txt /var/spool/cron/crontabs/root
RUN chmod 0644 /var/spool/cron/crontabs/root

CMD cron -f
```

**cron-schedule.txt**:
```
0 10 * * * cd /app && python Notebooklm_news_digest.py --config config.json > /var/log/digest.log 2>&1
```

#### Option C: Kubernetes Deployment

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: stm-digest
spec:
  schedule: "0 10 * * *"  # Daily at 10 AM
  jobTemplate:
    spec:
      template:
        spec:
          serviceAccountName: stm-digest
          containers:
          - name: stm-digest
            image: myregistry/stm-digest:latest
            env:
            - name: SKIP_BROWSER_AUTH
              value: "true"
            volumeMounts:
            - name: auth-cache
              mountPath: /.local/share/notebooklm-mcp
            - name: config
              mountPath: /app/config.json
              subPath: config.json
          volumes:
          - name: auth-cache
            secret:
              secretName: notebooklm-cache
          - name: config
            configMap:
              name: digest-config
          restartPolicy: OnFailure
```

---

## Key Configuration for Headless Mode

### config.json Settings:

```json
{
  "skip_browser_auth": true,
  "auth_timeout_seconds": 60,
  "auto_reauth": false,
  "answer_wait_seconds": 120,
  "cleanup_notebook_after": false,
  "output_file": "/var/log/stm_publishing_digest_{date}.md"
}
```

### Script Behavior:

1. **If auth tokens exist** (cached from local setup):
   - ✅ Uses them automatically
   - ✅ No browser interaction
   - ✅ Runs successfully in headless environment

2. **If auth tokens don't exist** and `skip_browser_auth=true`:
   - ⚠️ Warns that browser auth is needed
   - ⚠️ Asks for local setup

3. **If auth tokens don't exist** and `skip_browser_auth=false`:
   - ❌ Tries to open browser
   - ❌ Fails in headless environment (exit code 1)

---

## Troubleshooting

### "Not authenticated in headless environment"

```
❌  Not authenticated in headless environment.
    Pre-authenticate locally: python setup_auth.py
    Then copy ~/.local/share/notebooklm-mcp/ to deployment.
```

**Solution:**
1. Run `python setup_auth.py` on your local machine
2. Copy the `~/.local/share/notebooklm-mcp/` directory to deployment
3. Redeploy

### Tokens Expired in Production

```bash
# Re-authenticate locally
python setup_auth.py

# Re-package
cd ~
tar -czf notebooklm-cache.tar.gz .local/share/notebooklm-mcp/

# Update deployment
```

### Test Auth in Production

```bash
# SSH into production machine
python -c "
import asyncio
from Notebooklm_news_digest import *

async def test():
    cfg = load_config('config.json')
    params = _mcp_server_params(cfg['mcp_server'])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            health = _unwrap(await call_tool(session, 'get_health'))
            print('Auth status:', health)

asyncio.run(test())
"
```

---

## Summary

| Environment | Approach |
|---|---|
| **Local (dev)** | `python Notebooklm_news_digest.py` - uses browser auth |
| **Cloud/Docker/K8s** | Copy cached `~/.local/share/notebooklm-mcp/` + set `skip_browser_auth: true` |
| **CI/CD Pipeline** | Same as cloud - pre-fetch and cache credentials |
| **Scheduled Task** | Run with cron/APScheduler after setup |

**Best Practice:**
- ✅ Authenticate once locally with `setup_auth.py`
- ✅ Package credentials as part of deployment
- ✅ Set `skip_browser_auth: true` in production config
- ✅ Monitor logs for auth expiration
- ✅ Re-authenticate and redeploy if tokens expire
