# NotebookLM Authentication Setup Guide

## Problem
The MCP server uses Chrome/Playwright for OAuth authentication, which requires an X server. Your headless Linux environment doesn't have one, so authentication fails.

## Solution: Authenticate Once with Xvfb, Then Cache

### Step 1: Install Xvfb (One-time)
```bash
sudo apt-get update
sudo apt-get install -y xvfb
```

### Step 2: First-Time Authentication with Virtual Display
Authenticate once to create and cache the auth tokens:

```bash
# Option A: Run with Xvfb directly
xvfb-run -a python Notebooklm_news_digest.py --config config.json --dry-run

# Option B: Or set DISPLAY and run
export DISPLAY=:99
Xvfb :99 -screen 0 1280x900x24 &
python Notebooklm_news_digest.py --config config.json --dry-run
killall Xvfb
```

**What happens:**
1. Xvfb creates a virtual display
2. The MCP server launches Chrome in that virtual display
3. A browser window opens (or a URL is printed)
4. Complete the Google OAuth login
5. Auth tokens are cached in `~/.local/share/notebooklm-mcp/`

### Step 3: Verify Cached Tokens
Check that auth was successful:
```bash
ls -la ~/.local/share/notebooklm-mcp/
```

You should see files like `chrome_profile/` with stored credentials.

### Step 4: Future Runs (No interaction needed)
After auth tokens are cached, the script works in headless mode:

```bash
# This will use cached auth - no browser needed
python Notebooklm_news_digest.py --config config.json
```

The `skip_browser_auth: true` setting in config.json prevents the script from trying to re-authenticate.

---

## Troubleshooting

### "Xvfb not found" after install
```bash
which Xvfb
# If not in PATH, try:
/usr/bin/Xvfb instead of Xvfb
```

### "Missing X server" error persists
Check that Xvfb actually started:
```bash
ps aux | grep Xvfb
```

### Clear auth and start fresh
```bash
rm -rf ~/.local/share/notebooklm-mcp/
# Then repeat Step 2
```

### Test auth status without full digest
```bash
python -c "
import asyncio
from Notebooklm_news_digest import *

async def test():
    params = _mcp_server_params(load_config('config.json')['mcp_server'])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            health = _unwrap(await call_tool(session, 'get_health'))
            print('Auth status:', health)

asyncio.run(test())
"
```

---

## What Gets Cached
The NotebookLM MCP stores:
- Chrome user profile with Google cookies
- Session tokens in `~/.local/share/notebooklm-mcp/`
- These persist across script runs

Once cached, your headless environment can use them without re-authenticating.
