#!/bin/bash
# run_with_display.sh
# Wrapper to properly set up Xvfb and run the digest script

set -e

# Ensure deterministic auth cache location for NotebookLM MCP
export HOME="${HOME:-/home/$(whoami)}"
export XDG_DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
export XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"

AUTH_STATE="$XDG_DATA_HOME/notebooklm-mcp/browser_state/state.json"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${YELLOW}🖥️  Preparing NotebookLM digest runtime...${NC}"
echo -e "${YELLOW}🔐 Using auth cache: $AUTH_STATE${NC}"

if [ ! -f "$AUTH_STATE" ]; then
  echo -e "${RED}❌ No NotebookLM auth cache found at $AUTH_STATE${NC}"
  echo -e "${YELLOW}Please run setup_auth.py once in this environment (or copy the cache from a pre-authenticated machine):${NC}"
  echo -e "  cd /home/pavankrishna/Projets/notebookMcp/auto_news_digest"
  echo -e "  xvfb-run -a python setup_auth.py"
  echo -e ""
fi

if [ -f "$AUTH_STATE" ]; then
  STATE_MTIME=$(stat -c "%Y" "$AUTH_STATE" 2>/dev/null || echo "")
  if [ -n "$STATE_MTIME" ]; then
    NOW=$(date +%s)
    AGE_SECONDS=$((NOW - STATE_MTIME))
    AGE_HOURS=$((AGE_SECONDS / 3600))
    if [ "$AGE_HOURS" -ge 24 ]; then
      echo -e "${YELLOW}⚠️  Auth state is ${AGE_HOURS}h old (>24h). setup_auth may need refresh before full reliability.${NC}"
    fi
  fi
fi

HAS_SHOW_BROWSER=false
for arg in "$@"; do
  if [ "$arg" = "--show-browser" ]; then
    HAS_SHOW_BROWSER=true
    break
  fi
done

if [ "$HAS_SHOW_BROWSER" = true ]; then
    if [ -z "${DISPLAY:-}" ]; then
        echo -e "${RED}❌ --show-browser requested but no DISPLAY is set.${NC}"
        echo -e "${YELLOW}Set DISPLAY (e.g., :0) or run without --show-browser if you want hidden mode.${NC}"
        exit 1
    fi
    echo -e "${GREEN}✅ Using existing DISPLAY=$DISPLAY (no Xvfb)${NC}"
else
    # Find a free display number
    DISPLAY_NUM=99
    while [ -S "/tmp/.X11-unix/$DISPLAY_NUM" ]; do
        DISPLAY_NUM=$((DISPLAY_NUM + 1))
        if [ $DISPLAY_NUM -gt 120 ]; then
            echo -e "${RED}❌ Could not find free display${NC}"
            exit 1
        fi
    done

    DISPLAY_VAR=":$DISPLAY_NUM"
    echo -e "${GREEN}✅ Display: $DISPLAY_VAR${NC}"

    # Check if Xvfb is installed
    if ! command -v Xvfb &> /dev/null; then
        echo -e "${RED}❌ Xvfb not installed${NC}"
        echo "Install with: sudo apt-get install -y xvfb"
        exit 1
    fi

    echo -e "${YELLOW}🖥️  Starting Xvfb on $DISPLAY_VAR...${NC}"

    # Start Xvfb in background
    Xvfb $DISPLAY_VAR -screen 0 1280x900x24 -ac +extension GLX +render -noreset 2>/dev/null &
    XVFB_PID=$!

    # Give Xvfb time to start
    sleep 2

    # Check if Xvfb started successfully
    if ! kill -0 $XVFB_PID 2>/dev/null; then
        echo -e "${RED}❌ Failed to start Xvfb${NC}"
        exit 1
    fi

    echo -e "${GREEN}✅ Xvfb running (PID: $XVFB_PID)${NC}"

    # Set up cleanup on exit
    cleanup() {
        echo -e "${YELLOW}🧹 Cleaning up Xvfb...${NC}"
        if [ ! -z "$XVFB_PID" ] && kill -0 $XVFB_PID 2>/dev/null; then
            kill $XVFB_PID 2>/dev/null || true
            sleep 1
        fi
    }
    trap cleanup EXIT

    # Export DISPLAY and run the script
    export DISPLAY=$DISPLAY_VAR
fi

if [ "$HAS_SHOW_BROWSER" = false ]; then
    echo -e "${YELLOW}🧪 Running in hidden/Xvfb mode${NC}"
else
    echo -e "${YELLOW}🪟 Running in visible browser mode${NC}"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_CONFIG_FILE="$SCRIPT_DIR/config.json"

HAS_CONFIG_ARG=false
for arg in "$@"; do
  if [ "$arg" = "--config" ]; then
    HAS_CONFIG_ARG=true
    break
  fi
done

if [ "$HAS_CONFIG_ARG" = false ] && [ -f "$DEFAULT_CONFIG_FILE" ]; then
  echo -e "${YELLOW}📄 Using default config: $DEFAULT_CONFIG_FILE${NC}"
  set -- --config "$DEFAULT_CONFIG_FILE" "$@"
fi

echo -e "${YELLOW}📦 Running script with DISPLAY=$DISPLAY${NC}"
echo ""

python Notebooklm_news_digest.py "$@"
