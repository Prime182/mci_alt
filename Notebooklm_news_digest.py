#!/usr/bin/env python3
"""
STM Publishing Market Digest — Material Design 3 Edition
---------------------------------------------------------
Changes vs previous version:
  * Questions ask for compact, structured bullet responses.
  * _condense_answer() hard-caps bullets to MAX_BULLETS.
  * Full Material Design 3 (Material You) HTML email:
      - Hero card with animated gradient mesh (top story)
      - At-a-glance stats row (development count, deal count, landmark stat)
      - 2-col card grid for week-in-brief with color-coded category chips
      - Numbered signals list with per-signal priority colors
      - Timeline-style deals & launches section
      - Source chips footer
      - Staggered CSS animations on load, hover elevations, pulsing freshness badge
"""

from __future__ import annotations

import argparse
import asyncio
import ast
import json
import logging
import re
import smtplib
import ssl
from html import escape
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from urllib.parse import urlparse
from typing import Any, Iterable, Optional

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ImportError as exc:
    raise SystemExit("❌  'mcp' package not found. Run: pip install mcp") from exc

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)-8s  %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("stm-news-digest")

# ── Content limits ─────────────────────────────────────────────────────────────
MAX_BULLETS    = 5
MAX_DEAL_BULLETS = 9
MAX_PARA_CHARS = 320

# ── Config ─────────────────────────────────────────────────────────────────────
DEFAULT_CONFIG: dict[str, Any] = {
    "mcp_server": {
        "command": "/home/pavankrishna/Projets/notebookMcp/notebooklm-mcp/dist/index.js",
        "args": [], "env": {},
    },
    "notebook_name": "STM Publishing Market Digest",
    "news_websites": [
        "https://scholarlykitchen.sspnet.org/",
        "https://www.researchinformation.info/",
        "https://www.sspnet.org/",
        "http://stm-assoc.org/",
        "https://www.digital-science.com/",
        "https://www.stm-publishing.com/",
        "https://www.knowledgespeak.com/",
        "https://publishingperspectives.com/",
    ],
    "notebook_description": "STM publishing market intelligence digest from curated STM sources.",
    # ── Persona: VP of Product & Technology at TNQ Tech ──────────────────────────
    # TNQ Tech builds AI-enabled workflow tools (Proof Central, Page Central,
    # Integrity Central) for STM publishers. Clients: commercial publishers, learned
    # societies, university presses. Competitors: MPS Limited, Straive, Apex CoVantage,
    # diacriTech, Cenveo. Parent: Lumina Datamatics (since Dec 2024).
    "questions": [
        (
            "You are briefing the VP of Product & Technology at TNQ Tech — an AI-enabled "
            "scholarly publishing services company whose products (Proof Central, Page Central, "
            "Integrity Central) automate the author-to-publication workflow for STM publishers. "
            "TNQ's clients are commercial publishers, learned societies, and university presses. "
            "Its main competitors are MPS Limited, Straive, Apex CoVantage, and diacriTech. "
            "Give exactly 5 bullet points — one sentence each — covering STM publishing "
            "developments from the last 7 days that directly signal product strategy or "
            "technology investment decisions. "
            "Format each bullet on TWO lines — "
            "Line 1: [Short Title] — [one-sentence insight with implication for a publishing workflow technology company] "
            "Line 2: Source: [direct URL to the article or press release]. "
            "Cover these five themes in order: "
            "Publisher automation demand · AI & GenAI tooling for workflows · "
            "Accessibility & compliance deadlines · Competitor or partner moves · "
            "Open access economics affecting publisher spending. "
            "No preamble. No sub-bullets. Two lines per bullet only."
        ),
        (
            "You are advising the VP of Product & Technology at TNQ Tech, whose team builds "
            "AI-enabled scholarly publishing workflow tools: Proof Central (author proofing, "
            "40% faster), Page Central (automated pagination), and Integrity Central (image "
            "manipulation and plagiarism screening). "
            "List exactly 5 actionable signals from the last 7 days that should directly "
            "influence product roadmap decisions for these tools. "
            "Format each signal on TWO lines — "
            "Line 1: [Signal Name] — [what happened, the direct product or technology implication, and the recommended action — all in one sentence] "
            "Line 2: Source: [direct URL to the article or press release]. "
            "Prioritise signals about: AI integration in editorial workflows, accessibility "
            "compliance deadlines, publisher platform consolidation, author experience "
            "expectations, and content integrity threats. "
            "No preamble. Exactly 5 signals. Two lines per signal only."
        ),
        (
            "You are producing a competitive and market intelligence briefing for the VP of "
            "Product & Technology at TNQ Tech. "
            "List every merger, acquisition, partnership, funding announcement, or platform "
            "launch from the last 60 days relevant to: "
            "(1) scholarly publishing technology and workflow services, "
            "(2) AI tools integrated into editorial or production workflows, "
            "(3) open access infrastructure and APC platforms, "
            "(4) accessibility and compliance tooling for publishers. "
            "Mark with [COMPETITOR] any entry involving: "
            "MPS Limited, Straive, Apex CoVantage, diacriTech, or Cenveo. "
            "Format each item on TWO lines — "
            "Line 1: [Month Day, Year] [Org(s)] — [one-sentence description] "
            "Line 2: Source: [direct URL to the announcement or article]. "
            "No preamble. Most recent first. Two lines per item only."
        ),
    ],
    "question_labels": ["Executive Brief", "Roadmap Signals", "Market Intelligence"],
    "email": {
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 465,
        "use_ssl": True,
        "sender_email": "your_email@gmail.com",
        "sender_password": "",
        "recipients": ["recipient@example.com"],
        "subject": "TNQ Times · STM Digest — {date}",
        "brand_name": "TNQ TIMES",
        "brand_tagline": "STM PUBLISHING MARKET DIGEST",
    },
    "auto_reauth": False,
    "auth_timeout_seconds": 180,
    "skip_browser_auth": False,
    "auth_token": "",
    "reuse_existing_notebook": True,
    "cleanup_notebook_after": False,
    "answer_wait_seconds": 400,   # Prompt types ~100s + Gemini ~60-120s + 180s buffer. Never retry.
    "output_file": "stm_publishing_digest_{date}.md",
}


# ── Helpers ────────────────────────────────────────────────────────────────────

def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")

def render(template: str) -> str:
    return template.replace("{date}", today_str())

def load_config(path: str | None) -> dict[str, Any]:
    cfg = DEFAULT_CONFIG.copy()
    selected = Path(path) if path else Path(__file__).with_name("config.json")
    if selected.exists():
        with open(selected, encoding="utf-8") as fp:
            overrides = json.load(fp)
        cfg = _deep_merge(cfg, overrides)
        log.info("Loaded config from %s", selected)
    elif path:
        raise SystemExit(f"Config file not found: {path}")
    cfg["notebook_id"] = _coerce_notebook_id(cfg.get("notebook_id"))
    return cfg

def _deep_merge(base: dict, overrides: dict) -> dict:
    merged = dict(base)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


# ── MCP parsing ────────────────────────────────────────────────────────────────

def _iter_text_blocks(result: Any) -> Iterable[str]:
    if not result: return ()
    if hasattr(result, "content"):
        payload = getattr(result, "content")
        if isinstance(payload, list):
            texts: list[str] = []
            for item in payload:
                if hasattr(item, "text"): texts.append(str(item.text))
                elif isinstance(item, dict) and isinstance(item.get("text"), str): texts.append(item["text"])
            return texts
        if isinstance(payload, str): return (payload,)
    if isinstance(result, str): return (result,)
    if isinstance(result, dict) and isinstance(result.get("content"), str): return (result["content"],)
    return ()

def extract_content_text(result: Any) -> str:
    def _first_text(node: Any, depth: int = 0) -> Optional[str]:
        if depth > 8 or node is None: return None
        if isinstance(node, str):
            clean = node.strip()
            if not clean: return None
            if clean.startswith("{'") or clean.startswith("{\""):
                parsed = None
                try: parsed = json.loads(clean)
                except Exception: pass
                if parsed is None:
                    try: parsed = ast.literal_eval(clean)
                    except Exception: pass
                if parsed is not None:
                    nested = _first_text(parsed, depth + 1)
                    if nested: return nested
            return clean
        if isinstance(node, dict):
            for key in ("answer", "text", "content", "response", "result", "output", "message"):
                value = node.get(key)
                if isinstance(value, str) and value.strip():
                    nested = _first_text(value, depth + 1)
                    if nested: return nested
            nested_data = node.get("data")
            if nested_data is not None:
                nested = _first_text(nested_data, depth + 1)
                if nested: return nested
            for value in node.values():
                nested = _first_text(value, depth + 1)
                if nested: return nested
            return None
        if isinstance(node, list):
            for item in node:
                nested = _first_text(item, depth + 1)
                if nested: return nested
        return None
    text = "\n".join(_iter_text_blocks(result)).strip()
    if text: return text
    found = _first_text(result)
    if found: return found
    return str(result).strip() if result is not None else ""

def _sanitize_answer_text(answer: str) -> str:
    """
    Clean raw NotebookLM output into plain lines ready for bullet extraction.

    NotebookLM quirks handled here:
      1. Citation markers rendered as stray punctuation-only lines: ",", ".", ",\n."
         → These appear AFTER the real content line they annotate; strip them.
      2. Section-header lines: "Market moves", "Policy & compliance", etc.
         → Short lines with no em-dash separator are headers, not bullets; strip them.
      3. Continuation joins: if a real content line was split by a citation marker
         the sanitizer rejoins it by removing the empty/punctuation gaps.
      4. Generic noise: "EXTREMELY IMPORTANT:", bare digit lines, "..." lines.
    """
    if not answer:
        return ""

    # Normalise escape sequences and line endings
    cleaned = answer.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\r", "")

    # ── 1. Strip NotebookLM citation-artifact lines ──────────────────────────
    # Lines that are ONLY whitespace + any mix of: digits, commas, periods, spaces
    # e.g.  ","  "."  ",\n."  "1"  "2,3"
    cleaned = re.sub(r"(?m)^\s*[\d,.\s]+\s*$", "", cleaned)

    # ── 2. Strip generic noise ────────────────────────────────────────────────
    cleaned = re.sub(r"(?is)\n*EXTREMELY IMPORTANT:\s*.*$", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*[.•*–—\-]+\s*$", "", cleaned)
    # Strip Source: lines — extracted separately via _parse_bullets_with_sources
    cleaned = re.sub(r"(?im)^\s*[.,;]?\s*source\s*:\s*https?://\S*\s*$", "", cleaned)

    # ── 3. Strip known NotebookLM section-header lines ───────────────────────
    # These are short lines (≤ 40 chars) that contain NO em-dash separator and
    # look like category labels.  We match them exactly to avoid over-stripping.
    _SECTION_HEADERS = re.compile(
        r"(?im)^(market\s+moves?|policy\s*[&and]+\s*compliance|research\s+infrastructure"
        r"|technology\s*[&and]+\s*ai|publisher\s+strategy|tech(?:nology)?|ai\s*[&and]+\s*tech"
        r"|deals?\s*[&and]+\s*launches?|m\s*[&and]+\s*a)\s*:?\s*$"
    )
    cleaned = _SECTION_HEADERS.sub("", cleaned)

    # ── 4. Collapse whitespace artifacts from removals ────────────────────────
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)

    return cleaned.strip()

def _short_host(url: str) -> str:
    try:
        host = urlparse(url).hostname or url
        if host.startswith("www."): host = host[4:]
        return host.rstrip(".")
    except Exception: return url

def _format_sources(urls: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for u in urls:
        host = _short_host(u)
        if host and host not in seen:
            seen.add(host); ordered.append(host)
    return ordered

def _unwrap(payload: Any) -> Any:
    if isinstance(payload, dict) and "data" in payload: return payload["data"]
    return payload

def _is_auth_failure(payload: Any) -> bool:
    payload = _unwrap(payload)
    if isinstance(payload, dict) and payload.get("success") is False:
        err = str(payload.get("error", "")).lower()
        return "not authenticated" in err or "setup_auth" in err
    if isinstance(payload, str):
        lower = payload.lower()
        return "not authenticated" in lower or "setup_auth" in lower
    return False

def _extract_notebook_id(payload: Any) -> Optional[str]:
    if not payload: return None
    payload = _unwrap(payload)
    if isinstance(payload, dict):
        if payload.get("success") is False: return None
        data = payload.get("data")
        if isinstance(data, dict):
            nested = _extract_notebook_id(data)
            if nested: return nested
        for key in ("notebook_id", "id", "notebookId", "_id"):
            if payload.get(key): return str(payload[key])
        url = payload.get("notebook_url", "")
        if isinstance(url, str) and url:
            part = url.rstrip("/").split("/")[-1]
            if part: return part
    if isinstance(payload, str):
        text = payload.strip()
        if text: return text.split()[-1]
    return None

def _coerce_notebook_id(value: Any) -> Optional[str]:
    if not isinstance(value, str): return None
    text = value.strip()
    if not text: return None
    if "notebooklm.google.com/notebook/" in text.lower(): return _extract_notebook_id(text)
    return text

def _normalize_notebook_items(payload: Any) -> list[dict[str, Any]]:
    payload = _unwrap(payload)
    if isinstance(payload, dict):
        if payload.get("success") is False: return []
        data = payload.get("data", payload)
        if isinstance(data, dict): payload = data
        if isinstance(payload.get("notebooks"), list): return payload["notebooks"]
    if isinstance(payload, list): return payload
    return []

def _find_notebook_by_name(payload: Any, name: str) -> Optional[str]:
    target = name.strip().lower()
    for item in _normalize_notebook_items(payload):
        item_name = str(item.get("name", "")).strip().lower()
        if item_name == target or item_name.startswith(target):
            return _extract_notebook_id(item)
    return None

def _mcp_server_params(server_cfg: dict[str, Any], extra_env: dict[str, str] | None = None) -> StdioServerParameters:
    import os
    command = str(server_cfg.get("command", "")).strip()
    args = list(server_cfg.get("args", []))
    env: dict[str, str] = dict(server_cfg.get("env") or {})
    for key in ["DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "PATH", "HOME", "USER"]:
        if key not in env and key in os.environ: env[key] = os.environ[key]
    if extra_env: env.update(extra_env)
    return StdioServerParameters(command=command, args=args, env=env or None)


# ── MCP tool caller ────────────────────────────────────────────────────────────

async def call_tool(session: ClientSession, name: str, **kwargs) -> Any:
    log.debug("→ %s  args=%s", name, kwargs)
    result = await session.call_tool(name, arguments=kwargs)
    raw = extract_content_text(result)
    if not raw: return None
    try: return json.loads(raw)
    except json.JSONDecodeError: return raw


# ── Auth ───────────────────────────────────────────────────────────────────────

def _extract_url(payload: Any) -> Optional[str]:
    candidates: list[str] = []
    if isinstance(payload, str): candidates.append(payload)
    elif isinstance(payload, dict):
        for key in ("url", "auth_url", "login_url", "redirect_url", "link", "message", "text"):
            if isinstance(payload.get(key), str): candidates.append(payload[key])
        data = payload.get("data")
        if isinstance(data, dict):
            for key in ("url", "auth_url", "login_url", "redirect_url"):
                if isinstance(data.get(key), str): candidates.append(data[key])
        candidates.append(str(payload))
    url_re = re.compile(r"https?://\S+")
    for text in candidates:
        match = url_re.search(str(text))
        if match: return match.group(0).rstrip(".,;\"')")
    return None

async def ensure_auth(session: ClientSession, *, force_reauth=False, timeout_seconds=180, skip_browser_auth=False, headless_mode=False) -> None:
    import webbrowser
    health = _unwrap(await call_tool(session, "get_health"))
    if isinstance(health, dict) and health.get("authenticated") is True:
        log.info("🔐  Already authenticated"); return
    if skip_browser_auth or headless_mode:
        if headless_mode:
            raise RuntimeError("No cached auth tokens in headless mode. Pre-authenticate locally.")
        log.warning("⚠️  Not authenticated and skip_browser_auth=True."); return
    auth_tool = "re_auth" if force_reauth else "setup_auth"
    log.warning("⚠️  Not authenticated — calling '%s' …", auth_tool)
    try: auth_result = await call_tool(session, auth_tool)
    except Exception as exc: raise RuntimeError(f"Could not call {auth_tool}.") from exc
    auth_url = _extract_url(auth_result)
    if auth_url:
        log.info("🌐  Opening browser …"); opened = webbrowser.open(auth_url)
        if not opened: print(f"\n⚠️   Open manually:\n    {auth_url}\n")
    else: log.warning("No login URL found: %s", auth_result)
    poll_interval, elapsed = 8, 0
    while elapsed < timeout_seconds:
        await asyncio.sleep(poll_interval); elapsed += poll_interval
        health = _unwrap(await call_tool(session, "get_health"))
        if isinstance(health, dict) and health.get("authenticated") is True:
            log.info("✅  Authenticated after %ds", elapsed); return
    raise RuntimeError(f"Auth timed out after {timeout_seconds}s.")


# ── Notebook resolution ────────────────────────────────────────────────────────

async def resolve_notebook(session: ClientSession, cfg: dict[str, Any]) -> Optional[str]:
    explicit = _coerce_notebook_id(cfg.get("notebook_id"))
    if explicit: log.info("🎯  Using notebook_id: %s", explicit); return str(explicit)
    notebook_name = str(cfg.get("notebook_name", "")).strip()
    explicit_name = _coerce_notebook_id(notebook_name) if "notebooklm.google.com/notebook/" in notebook_name.lower() else None
    if explicit_name: return explicit_name
    if not cfg.get("reuse_existing_notebook", True):
        log.error("❌  reuse_existing_notebook=false and no notebook_id provided."); return None
    notebook_name = render(cfg["notebook_name"])
    if cfg.get("reuse_existing_notebook", True):
        hits = await call_tool(session, "search_notebooks", query=notebook_name)
        existing = _find_notebook_by_name(hits, notebook_name)
        if existing: log.info("♻️  Reusing notebook: %s", existing); return existing
    log.info("📒  Creating notebook '%s' …", notebook_name)
    create_result = await call_tool(session, "create_notebook_with_websites", notebook_name=notebook_name, website_urls=cfg["news_websites"])
    if _is_auth_failure(create_result): log.error("❌  Not authenticated."); return None
    created_id = _extract_notebook_id(create_result)
    if created_id: log.info("🧠  Notebook created: %s", created_id); return created_id
    hits = await call_tool(session, "search_notebooks", query=notebook_name)
    return _find_notebook_by_name(hits, notebook_name)


# ── Content processing ─────────────────────────────────────────────────────────

def _extract_source_url(text: str) -> tuple[str, str]:
    """
    Peel a "Source: https://..." line from a single bullet string.
    Used when a bullet has already been pre-parsed with its URL attached.
    """
    url = ""
    lines = text.split("\n")
    clean_lines = []
    for ln in lines:
        m = re.match(r"(?i)^\s*[.,;]?\s*source\s*:\s*(https?://\S+)", ln.strip())
        if m:
            url = m.group(1).rstrip(".,);")
        else:
            clean_lines.append(ln)
    return "\n".join(clean_lines).strip(), url


def _parse_bullets_with_sources(raw_answer: str, max_bullets: int = MAX_BULLETS) -> list[tuple[str, str]]:
    """
    Parse a raw NotebookLM answer into a list of (bullet_text, source_url) tuples
    BEFORE any sanitization strips the Source: lines.

    NotebookLM is prompted to output each item as two lines:
        Line 1: [Title] — body
        Line 2: Source: https://...

    This function groups those pairs and returns them together so the URL
    survives through to the HTML renderer.
    """
    _STARTER = re.compile(
        r"^(?:"
        r"\[.{2,}"              # [Title] format
        r"|[•*\-]\s+\S"      # bullet marker
        r"|\d+[.)]\s+\S"     # numbered list
        r"|.{3,}\s[—–]\s"     # plain "Title — body" or "Date Org — body"
        r")"
    )
    _SOURCE = re.compile(
        r"(?i)^\s*[.,;]?\s*source\s*:\s*(https?://\S+)"
    )  # handles ". Source:", ", Source:", "Source:" prefixes
    _STRIP_SECTION = re.compile(
        r"(?im)^(market\s+moves?|policy.*compliance|research\s+infra|"
        r"technology.*ai|publisher\s+strategy|executive\s+brief|"
        r"roadmap\s+signals?|market\s+intelligence)\s*:?\s*$"
    )
    _CITATION_JUNK = re.compile(r"(?m)^\s*[\d,\.\s]+\s*$")

    lines = raw_answer.replace("\r\n", "\n").replace("\r", "").split("\n")
    pairs: list[tuple[str, str]] = []   # (bullet_text, url)
    current_bullet: str = ""
    current_url: str = ""

    for ln in lines:
        ln_s = ln.strip()
        if not ln_s:
            continue
        if _CITATION_JUNK.match(ln_s) or _STRIP_SECTION.match(ln_s):
            continue

        src_m = _SOURCE.match(ln_s)
        if src_m:
            # This line is a Source: URL — attach to current bullet
            current_url = src_m.group(1).rstrip(".,);")
        elif _STARTER.match(ln_s):
            # Save any previous bullet
            if current_bullet:
                pairs.append((current_bullet.strip(), current_url))
            current_bullet = ln_s
            current_url = ""
        else:
            # Continuation line — append to current bullet
            if current_bullet:
                current_bullet = current_bullet.rstrip(" ,") + " " + ln_s

    # Flush last bullet
    if current_bullet:
        pairs.append((current_bullet.strip(), current_url))

    # Strip bullet markers from text, clean trailing junk
    result = []
    for text, url in pairs:
        text = re.sub(r"^[•*\-]\s+", "", text)
        text = re.sub(r"^\d+[.)]\s+", "", text)
        text = text.rstrip(" ,.")
        if len(text) > 15:
            result.append((text, url))

    return result[:max_bullets]


def _condense_answer(answer: str, max_bullets: int = MAX_BULLETS) -> list[str]:
    """
    Extract up to max_bullets clean bullet strings from raw NotebookLM output.

    NotebookLM produces several bullet formats — all are handled:
      A) [Short Title] — one-sentence body.          ← asked format, no leading marker
      B) • Title — body  /  - Title — body           ← classic bullet markers
      C) 1. Title — body  /  1) Title — body         ← numbered list
      D) [March 5, 2026] Org — description           ← deals format
      E) Plain paragraphs (fallback: split by sentence)

    After sanitisation, continuation lines that got separated by citation markers
    are rejoined: a line that does NOT start with `[` or a bullet marker and
    follows a partial bullet is appended to that bullet.
    """
    cleaned = _sanitize_answer_text(answer)
    if not cleaned:
        return []

    raw_lines = [ln.strip() for ln in cleaned.split("\n")]

    # ── Pass 1: Join continuation lines ───────────────────────────────────────
    # A "starter" line begins with `[`, a bullet marker, or a digit+period.
    # Everything else following a starter (before the next starter) is a continuation.
    _STARTER = re.compile(
        r"^(?:"
        r"\[.{2,}"           # [Title] or [Date] format
        r"|[•*\-]\s+\S"      # bullet marker
        r"|\d+[.)]\s+\S"     # numbered list
        r")"
    )

    joined: list[str] = []
    for ln in raw_lines:
        if not ln:
            continue
        if _STARTER.match(ln):
            joined.append(ln)
        elif joined:
            # continuation — append to the previous line with a space
            joined[-1] = joined[-1].rstrip(" ,") + " " + ln
        # else: orphan line before any starter → skip

    # Fallback: if join produced nothing, use all non-empty lines
    if not joined:
        joined = [ln for ln in raw_lines if ln]

    # ── Pass 2: Extract bullet text from each joined line ─────────────────────
    bullets: list[str] = []
    for ln in joined:
        # Strip leading bullet markers
        ln = re.sub(r"^[•*\-]\s+", "", ln)
        ln = re.sub(r"^\d+[.)]\s+", "", ln)

        # Strip trailing stray citation punctuation that survived joining
        ln = ln.rstrip(" ,.")

        if len(ln) > 15:   # ignore very short residual lines
            bullets.append(ln)

    if bullets:
        return bullets[:max_bullets]

    # ── Fallback: sentence-split the full text ─────────────────────────────────
    all_text = " ".join(joined)
    sentences = re.split(r"(?<=[.!?])\s+", all_text)
    result: list[str] = []
    for s in sentences:
        s = s.strip().rstrip(" ,.")
        if len(s) > 20:
            if len(s) > MAX_PARA_CHARS:
                s = s[:MAX_PARA_CHARS].rsplit(" ", 1)[0] + "…"
            result.append(s)
        if len(result) >= max_bullets:
            break
    return result

def _bullet_label(text: str) -> tuple[str, str]:
    """
    Split a bullet into (label, body) for display.

    Handles all three NotebookLM title formats:
      [Short Title] — body          →  "Short Title", "body"
      [March 5, 2026] Org — body    →  "March 5, 2026 · Org", "body"
      Plain Title — body            →  "Title", "body"
    """
    # [Bracketed] — body
    m = re.match(r"^\[([^\]]{2,80})\]\s*(?:([^—–\n]{1,60}?)\s*)?[—–]\s*(.+)$", text, re.S)
    if m:
        bracket = m.group(1).strip()
        org = (m.group(2) or "").strip()
        body = m.group(3).strip()
        label = f"{bracket} · {org}" if org else bracket
        return label, body
    # Plain Title — body (no brackets)
    m = re.match(r"^(.{4,65}?)\s*[—–:]\s*(.+)$", text, re.S)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return "", text

# TNQ competitors — flagged as a distinct category for the VP persona
_TNQ_COMPETITORS = {
    "mps limited", "mps group", "straive", "spi global",
    "apex covantage", "apex co-vantage", "diacritech", "cenveo",
    "lumina datamatics",   # parent — cross-group moves matter
}

def _detect_category(text: str) -> str:
    t = text.lower()
    # Competitor moves surface first — highest strategic relevance for TNQ leadership
    if any(c in t for c in _TNQ_COMPETITORS) or "[competitor]" in t:
        return "competitor"
    if any(w in t for w in ["ai", "llm", "genai", "generative", "machine learning",
                             "workflow", "automation", "crocodile", "proof central",
                             "page central", "integrity central", "scite", "rvrite"]):
        return "ai"
    if any(w in t for w in ["open access", " oa", "apc", "pledge to open",
                             "equity", "global south", "research4life", "coalition"]):
        return "oa"
    if any(w in t for w in ["policy", "compliance", "disclosure", "ada", "wcag",
                             "accessibility", "taxonomy", "standard", "title ii",
                             "regulation", "deadline", "mandate"]):
        return "compliance"
    if any(w in t for w in ["deal", "acqui", "partner", "launch", "pilot",
                             "fund", "mou", "merger", "milestone", "invest", "raised"]):
        return "deals"
    return "market"

def _extract_landmark_stat(bullets: list[str]) -> tuple[str, str]:
    """Try to pull a percentage or round number from bullets as a hero stat."""
    for b in bullets:
        m = re.search(r"(\d+(?:\.\d+)?%|\d{2,4}(?:,\d{3})+|\d{2,3})", b)
        if m:
            num = m.group(1)
            context = b[max(0, m.start()-30):m.end()+40].strip()
            label = re.sub(r"\s{2,}", " ", context[:40]).strip().rstrip(",;.")
            return num, label
    return "—", "Landmark stat"


# ── Material Design 3 HTML email ───────────────────────────────────────────────

_M3_CSS = """
:root {
  --md-primary: #1B5E9E;
  --md-primary-container: #D5E3FF;
  --md-on-primary-container: #001A41;
  --md-secondary: #006874;
  --md-tertiary: #6750A4;
  --md-surface: #FEFBFF;
  --md-surface-1: #F0F4FF;
  --md-on-surface: #1C1B1F;
  --md-on-surface-variant: #49454F;
  --md-outline: #79747E;
  --md-outline-variant: #CAC4D0;
  --md-bg: #ECE6F0;
  --cat-market: #1565C0; --cat-market-bg: #E3F2FD;
  --cat-ai:     #6750A4; --cat-ai-bg:     #F3E5F5;
  --cat-policy: #BF360C; --cat-policy-bg: #FBE9E7;
  --cat-oa:     #1B5E20; --cat-oa-bg:     #E8F5E9;
  --cat-deals:  #E65100; --cat-deals-bg:  #FFF3E0;
  --cat-competitor: #B71C1C; --cat-competitor-bg: #FDE8E8;
  --cat-compliance: #BF360C; --cat-compliance-bg: #FBE9E7;
  --r-sm:8px; --r-md:12px; --r-lg:16px; --r-xl:28px;
  --elev-1:0 1px 2px rgba(0,0,0,.07),0 1px 3px 1px rgba(0,0,0,.05);
  --elev-2:0 1px 2px rgba(0,0,0,.09),0 2px 6px 2px rgba(0,0,0,.07);
  --elev-3:0 4px 8px 3px rgba(0,0,0,.06),0 1px 3px rgba(0,0,0,.09);
}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--md-bg);font-family:'DM Sans',-apple-system,BlinkMacSystemFont,sans-serif;color:var(--md-on-surface);-webkit-font-smoothing:antialiased;padding-bottom:40px}
.wrapper{max-width:680px;margin:0 auto;padding:16px 16px 32px}
.app-bar{display:flex;justify-content:space-between;align-items:center;padding:20px 0 12px;animation:slideDown .5s ease both}
.app-bar-brand{font-size:12px;font-weight:600;letter-spacing:2px;text-transform:uppercase;color:var(--md-primary)}
.fresh-badge{display:flex;align-items:center;gap:6px;background:#E8F5E9;color:#1B5E20;font-size:11px;font-weight:600;letter-spacing:.5px;padding:5px 12px;border-radius:100px}
.fresh-dot{width:7px;height:7px;border-radius:50%;background:#43A047;animation:pulse 2.2s ease-in-out infinite}
@keyframes pulse{0%,100%{opacity:1;transform:scale(1)}50%{opacity:.55;transform:scale(.8)}}
.hero-card{border-radius:var(--r-xl);overflow:hidden;margin:4px 0 16px;animation:slideUp .65s .05s ease both;box-shadow:var(--elev-3)}
.hero-gradient{background:linear-gradient(135deg,#0D3B76 0%,#1B5E9E 45%,#6750A4 100%);background-size:300% 300%;animation:gradShift 12s ease infinite;padding:34px 28px 28px;color:white;position:relative;overflow:hidden}
.hero-gradient::before{content:'';position:absolute;top:-60px;right:-60px;width:280px;height:280px;border-radius:50%;background:radial-gradient(circle,rgba(255,255,255,.1) 0%,transparent 70%);pointer-events:none}
.hero-gradient::after{content:'';position:absolute;bottom:-80px;left:-30px;width:300px;height:300px;border-radius:50%;background:radial-gradient(circle,rgba(103,80,164,.4) 0%,transparent 70%);pointer-events:none}
@keyframes gradShift{0%,100%{background-position:0% 50%}50%{background-position:100% 50%}}
.hero-eyebrow{font-size:10px;font-weight:600;letter-spacing:2px;text-transform:uppercase;opacity:.75;margin-bottom:12px;position:relative;z-index:1}
.hero-headline{font-family:'DM Serif Display',Georgia,serif;font-size:26px;line-height:1.22;margin-bottom:14px;position:relative;z-index:1}
.hero-body{font-size:14px;line-height:1.65;opacity:.88;position:relative;z-index:1}
.hero-footer{margin-top:18px;padding-top:14px;border-top:1px solid rgba(255,255,255,.2);display:flex;justify-content:space-between;align-items:center;font-size:11px;opacity:.65;letter-spacing:.4px;position:relative;z-index:1}
.hero-tag{background:rgba(255,255,255,.15);padding:3px 10px;border-radius:100px;font-weight:600;font-size:10px;letter-spacing:.5px;text-transform:uppercase}
/* ── Stats strip — table-based, renders in all email clients ── */
.stats-strip{width:100%;border-collapse:separate;border-spacing:8px 0;margin:0 0 20px;animation:slideUp .6s .15s ease both}
.stats-strip td{background:var(--md-surface);border-radius:var(--r-lg);padding:0;width:33.33%;box-shadow:var(--elev-1);vertical-align:middle;transition:box-shadow .2s,transform .2s}
.stats-strip td:hover{box-shadow:var(--elev-2)}
.stat-inner{padding:16px 12px 14px;text-align:center}
.stat-num{font-family:'DM Serif Display',Georgia,serif;font-size:32px;color:var(--md-primary);line-height:1;margin-bottom:4px}
.stat-icon{font-size:18px;line-height:1;margin-bottom:6px}
.stat-lbl{font-size:10.5px;color:var(--md-on-surface-variant);font-weight:500;letter-spacing:.3px;line-height:1.35}
/* ── Section header ── */
.sec-header{display:flex;align-items:center;gap:10px;margin:28px 0 14px}
.sec-icon{width:32px;height:32px;min-width:32px;min-height:32px;border-radius:8px;flex-shrink:0;overflow:hidden;text-align:center;line-height:32px;font-size:15px;display:block}
.sec-title{font-size:11px;font-weight:700;letter-spacing:1.8px;text-transform:uppercase;color:var(--md-on-surface-variant)}
/* ── Category chips ── */
.chip{display:inline-block;padding:2px 9px;border-radius:100px;font-size:9.5px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;margin-bottom:8px;line-height:1.6}
.chip.market{background:var(--cat-market-bg);color:var(--cat-market)}
.chip.ai{background:var(--cat-ai-bg);color:var(--cat-ai)}
.chip.policy{background:var(--cat-policy-bg);color:var(--cat-policy)}
.chip.oa{background:var(--cat-oa-bg);color:var(--cat-oa)}
.chip.deals{background:var(--cat-deals-bg);color:var(--cat-deals)}
.chip.competitor{background:#FDE8E8;color:#B71C1C}
.chip.compliance{background:var(--cat-policy-bg);color:var(--cat-policy)}\n/* View Source button */\n.src-btn{display:inline-block;margin-top:10px;padding:4px 12px;border-radius:100px;font-size:10.5px;font-weight:600;letter-spacing:.4px;color:#1B5E9E;background:#E8F0FE;text-decoration:none;border:1px solid #C5D8FF;transition:background .15s}\n.src-btn:hover{background:#C5D8FF}\n.deal-src-btn{display:inline-block;margin-top:6px;padding:3px 10px;border-radius:100px;font-size:10px;font-weight:600;letter-spacing:.3px;color:#1B5E9E;background:#E8F0FE;text-decoration:none;border:1px solid #C5D8FF}
/* ── Brief feed — single column, left accent bar ── */
.brief-feed{width:100%}
.brief-item{display:flex;gap:0;margin-bottom:10px;animation:slideUp .55s ease both}
.brief-accent{width:4px;border-radius:4px 0 0 4px;flex-shrink:0;min-height:100%}
.brief-card{flex:1;background:var(--md-surface);border-radius:0 var(--r-lg) var(--r-lg) 0;padding:16px 18px;box-shadow:var(--elev-1);transition:box-shadow .2s,transform .2s}
.brief-item:hover .brief-card{box-shadow:var(--elev-2);transform:translateX(2px)}
.card-headline{font-size:14px;font-weight:600;line-height:1.35;margin-bottom:5px}
.card-body{font-size:13px;line-height:1.62;color:var(--md-on-surface-variant)}
.signals-list{background:var(--md-surface);border-radius:var(--r-xl);overflow:hidden;box-shadow:var(--elev-1);animation:slideUp .6s .35s ease both}
.signal-item{display:flex;gap:14px;padding:16px 20px;border-bottom:1px solid var(--md-outline-variant);align-items:flex-start;transition:background .15s;cursor:default}
.signal-item:hover{background:var(--md-surface-1)}
.signal-item:last-child{border-bottom:none}
.signal-num{width:30px;height:30px;border-radius:50%;font-size:13px;font-weight:700;display:flex;align-items:center;justify-content:center;flex-shrink:0;margin-top:1px}
.signal-title{font-size:14px;font-weight:600;margin-bottom:4px}
.signal-body{font-size:12.5px;color:var(--md-on-surface-variant);line-height:1.58}
.deals-list{position:relative;animation:slideUp .6s .45s ease both}
.deals-list::before{content:'';position:absolute;left:52px;top:12px;bottom:12px;width:2px;background:var(--md-outline-variant);border-radius:1px}
.deal-item{display:flex;gap:0;margin-bottom:12px;align-items:flex-start}
.deal-date{width:60px;flex-shrink:0;text-align:right;padding-right:14px;font-size:10px;font-weight:600;color:var(--md-on-surface-variant);letter-spacing:.3px;padding-top:14px;line-height:1.2;text-transform:uppercase}
.deal-dot{width:12px;height:12px;border-radius:50%;flex-shrink:0;margin:13px 10px 0 -5px;position:relative;z-index:1;box-shadow:0 0 0 3px var(--md-bg)}
.deal-card{flex:1;background:var(--md-surface);border-radius:var(--r-md);padding:12px 16px;box-shadow:var(--elev-1);transition:box-shadow .2s}
.deal-card:hover{box-shadow:var(--elev-2)}
.deal-org{font-size:13px;font-weight:600;margin-bottom:3px}
.deal-desc{font-size:12px;color:var(--md-on-surface-variant);line-height:1.55}
.footer{margin-top:28px;padding:22px;background:var(--md-surface);border-radius:var(--r-xl);box-shadow:var(--elev-1);animation:slideUp .6s .55s ease both}
.footer-label{font-size:10px;font-weight:600;letter-spacing:1.5px;text-transform:uppercase;color:var(--md-on-surface-variant);margin-bottom:12px}
.source-chips{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:14px}
.source-chip{background:#F4F1FA;color:var(--md-on-surface-variant);border-radius:100px;font-size:11px;padding:4px 11px;font-weight:500}
.footer-meta{font-size:11px;color:var(--md-outline);margin-top:4px}
@keyframes slideUp{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:translateY(0)}}
@keyframes slideDown{from{opacity:0;transform:translateY(-10px)}to{opacity:1;transform:translateY(0)}}
@media(max-width:480px){
  .cards-grid{grid-template-columns:1fr}
  .hero-headline{font-size:21px}
  .stat-num{font-size:28px}
}
"""

_CHIP_LABELS = {"market": "Market", "ai": "AI · Workflow", "compliance": "Compliance", "oa": "Open Access", "deals": "Deals", "competitor": "Competitor"}
_SIGNAL_COLORS = ["#1B5E9E", "#006874", "#6750A4", "#BF360C", "#1B5E20"]
_THIS_WEEK = {"mar 5", "mar 6", "mar 4", "mar 3", "mar 2", "mar 1"}


def _chip_html(category: str) -> str:
    label = _CHIP_LABELS.get(category, "Market")
    return f'<span class="chip {category}">{label}</span>'


def _parse_deal_date(label: str) -> Optional[datetime]:
    """
    Parse a date like "March 5, 2026" or "March 5" from a bullet label string.
    Returns a datetime if parseable, else None.
    """
    for pattern in (
        r"(\w+ \d{1,2},?\s*\d{4})",   # "March 5, 2026"
        r"(\w+ \d{1,2})",              # "March 5"
    ):
        m = re.search(pattern, label)
        if m:
            raw = m.group(1).strip().rstrip(",")
            for fmt in ("%B %d %Y", "%B %d, %Y", "%B %d"):
                try:
                    dt = datetime.strptime(raw, fmt)
                    if dt.year == 1900:          # no year in string — assume current year
                        dt = dt.replace(year=datetime.now().year)
                    return dt
                except ValueError:
                    continue
    return None


def _count_deals_last_n_days(deal_bullets: list[str], days: int = 7) -> int:
    """
    Count deal bullets whose parsed date falls within the last `days` days
    (rolling window from today).  Always returns a reliable integer; falls
    back to total deal count only if date parsing yields nothing at all.
    """
    from datetime import timedelta
    cutoff = datetime.now() - timedelta(days=days)
    count = 0
    parseable = 0
    for b in deal_bullets:
        lbl, _ = _bullet_label(b)
        dt = _parse_deal_date(lbl)
        if dt is not None:
            parseable += 1
            if dt >= cutoff:
                count += 1
    return count if parseable > 0 else len(deal_bullets)


def build_html_email(
    title: str,
    sections: list[dict[str, str]],
    sources: list[str],
    brand_name: str = "TNQ TIMES",
    **_,
) -> str:
    issue_date = datetime.now().strftime("%A, %d %B %Y")
    gen_time = datetime.now().strftime("%H:%M")
    src_hosts = _format_sources(sources)

    # ── Derive content — pre-parse (text, url) pairs before sanitization ───────
    brief_pairs  = _parse_bullets_with_sources(sections[0]["answer"]) if len(sections) > 0 else []
    signal_pairs = _parse_bullets_with_sources(sections[1]["answer"]) if len(sections) > 1 else []
    deal_pairs   = _parse_bullets_with_sources(sections[2]["answer"], max_bullets=MAX_DEAL_BULLETS) if len(sections) > 2 else []

    # Unpack for backwards-compat with stats logic that uses plain text lists
    brief_bullets  = [t for t, _ in brief_pairs]
    signal_bullets = [t for t, _ in signal_pairs]
    deal_bullets   = [t for t, _ in deal_pairs]

    # Hero = first brief bullet
    hero_text, _hero_url = brief_pairs[0] if brief_pairs else ("", "")
    hero_label, hero_body = _bullet_label(hero_text) if hero_text else ("This Week in STM", "")
    hero_cat = _detect_category(hero_label + " " + hero_body)

    # ── Stats — persona-relevant KPIs for VP Product & Technology ────────────
    all_brief_signal = brief_bullets + signal_bullets

    # KPI 1: AI & workflow signals (things that affect TNQ's product roadmap)
    stat_ai = sum(
        1 for b in all_brief_signal
        if _detect_category(_bullet_label(b)[0] + " " + _bullet_label(b)[1]) == "ai"
    )

    stat_deals = len(deal_bullets)

    # KPI 3: Launches THIS week — count deal bullets whose label contains a
    # month+day matching the current ISO week.  Derived from date parsing only,
    # never from keyword detection, so it is always a clean, reliable integer.
    # KPI 3: Launches in last 7 days — rolling window, date-parsed from bullet
    # labels. Never relies on keyword detection. Always a clean integer.
    stat_this_week = _count_deals_last_n_days(deal_bullets, days=7)

    # ── Hero HTML ───────────────────────────────────────────────────────────
    hero_tag = _CHIP_LABELS.get(hero_cat, "Market")
    hero_html = f"""
    <div class="hero-card">
      <div class="hero-gradient">
        <div class="hero-eyebrow">🎯 Top Roadmap Signal This Week</div>
        <div class="hero-headline">{escape(hero_label)}</div>
        <div class="hero-body">{escape(hero_body)}</div>
        <div class="hero-footer">
          <span>Week of {today_str()}</span>
          <span class="hero-tag">{escape(hero_tag)}</span>
        </div>
      </div>
    </div>"""

    # ── Stats HTML — persona KPIs in a <table> (renders in all email clients) ──
    stats_html = f"""
    <table class="stats-strip" cellpadding="0" cellspacing="0" role="presentation">
      <tr>
        <td>
          <div class="stat-inner">
            <div class="stat-icon">🤖</div>
            <div class="stat-num" style="color:#6750A4">{stat_ai}</div>
            <div class="stat-lbl">AI &amp; workflow<br>signals</div>
          </div>
        </td>
        <td>
          <div class="stat-inner">
            <div class="stat-icon">🏢</div>
            <div class="stat-num" style="color:#E65100">{stat_deals}</div>
            <div class="stat-lbl">Market<br>moves</div>
          </div>
        </td>
        <td>
          <div class="stat-inner">
            <div class="stat-icon">🚀</div>
            <div class="stat-num" style="color:#006874">{stat_this_week}</div>
            <div class="stat-lbl">New launches<br>this week</div>
          </div>
        </td>
      </tr>
    </table>"""

    # ── Brief feed HTML — full-width vertical stack with left accent bar ───────
    # Accent colour per category
    _ACCENT_COLORS = {
        "market": "#1565C0", "ai": "#6750A4",
        "compliance": "#BF360C", "oa": "#1B5E20",
        "deals": "#E65100", "competitor": "#B71C1C",
    }
    brief_items = []
    for i, (b, b_url) in enumerate(brief_pairs[1:]):
        lbl, body = _bullet_label(b)
        cat = _detect_category(lbl + " " + body)
        accent = _ACCENT_COLORS.get(cat, "#1565C0")
        src_btn = f'''<a class="src-btn" href="{b_url}" target="_blank" rel="noopener">↗ View Source</a>''' if b_url else ""
        brief_items.append(f"""
        <div class="brief-item" style="animation-delay:{0.25 + i * 0.07:.2f}s">
          <div class="brief-accent" style="background:{accent}"></div>
          <div class="brief-card">
            {_chip_html(cat)}
            <div class="card-headline">{escape(lbl) if lbl else escape(b[:80])}</div>
            <div class="card-body">{escape(body) if lbl else ""}</div>
            {src_btn}
          </div>
        </div>""")

    brief_html = f"""
    <div class="sec-header">
      <span class="sec-icon" style="background:#E3F2FD">📋</span>
      <span class="sec-title">Executive Brief</span>
    </div>
    <div class="brief-feed">{"".join(brief_items)}</div>"""

    # ── Signals HTML ────────────────────────────────────────────────────────
    signal_items = []
    for i, (b, b_url) in enumerate(signal_pairs):
        lbl, body = _bullet_label(b)
        col = _SIGNAL_COLORS[i % len(_SIGNAL_COLORS)]
        src_btn = f'''<a class="src-btn" href="{b_url}" target="_blank" rel="noopener">↗ View Source</a>''' if b_url else ""
        signal_items.append(f"""
        <div class="signal-item">
          <div class="signal-num" style="background:{col}20;color:{col}">{i + 1}</div>
          <div class="signal-content">
            <div class="signal-title">{escape(lbl) if lbl else escape(b[:70])}</div>
            <div class="signal-body">{escape(body) if lbl else ""}</div>
            {src_btn}
          </div>
        </div>""")

    signals_html = f"""
    <div class="sec-header">
      <span class="sec-icon" style="background:#EDE7F6">🎯</span>
      <span class="sec-title">Roadmap Signals</span>
    </div>
    <div class="signals-list">{"".join(signal_items)}</div>"""

    # ── Deals timeline HTML ─────────────────────────────────────────────────
    deal_items = []
    for b, b_url in deal_pairs:
        date_m = re.match(r"^\[?(\w{3,9}\.?\s+\d{1,2}(?:,?\s*\d{4})?)\]?\s*[—–:,-]?\s*(.+)$", b)
        date_str = date_m.group(1).strip().rstrip(",") if date_m else "—"
        body = date_m.group(2).strip() if date_m else b
        is_recent = any(d in date_str.lower() for d in _THIS_WEEK)
        dot_color = "#1B5E9E" if is_recent else "#CAC4D0"
        lbl, desc = _bullet_label(body)
        src_btn = f'''<a class="deal-src-btn" href="{b_url}" target="_blank" rel="noopener">↗ View Source</a>''' if b_url else ""
        deal_items.append(f"""
        <div class="deal-item">
          <div class="deal-date">{escape(date_str)}</div>
          <div class="deal-dot" style="background:{dot_color}"></div>
          <div class="deal-card">
            <div class="deal-org">{escape(lbl) if lbl else escape(body[:60])}</div>
            <div class="deal-desc">{escape(desc) if lbl else ""}</div>
            {src_btn}
          </div>
        </div>""")

    deals_html = f"""
    <div class="sec-header">
      <span class="sec-icon" style="background:#FFF3E0">📡</span>
      <span class="sec-title">Market Intelligence</span>
    </div>
    <div class="deals-list">{"".join(deal_items)}</div>"""

    # ── Footer ──────────────────────────────────────────────────────────────
    source_chip_html = "".join(f'<span class="source-chip">{escape(s)}</span>' for s in src_hosts)
    footer_html = f"""
    <div class="footer">
      <div class="footer-label">Intelligence Sources</div>
      <div class="source-chips">{source_chip_html}</div>
      <div class="footer-meta">Auto-generated · TNQ Tech · {issue_date} at {gen_time}</div>
    </div>"""

    # ── Assemble ────────────────────────────────────────────────────────────
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,300;0,9..40,400;0,9..40,500;0,9..40,600;1,9..40,400&family=DM+Serif+Display:ital@0;1&display=swap" rel="stylesheet">
  <title>{escape(title)}</title>
  <style>{_M3_CSS}</style>
</head>
<body>
<div class="wrapper">
  <div class="app-bar">
    <div class="app-bar-brand">{escape(brand_name)} · STM Digest</div>
    <div class="fresh-badge"><div class="fresh-dot"></div>Fresh Today</div>
  </div>
  {hero_html}
  {stats_html}
  {brief_html}
  {signals_html}
  {deals_html}
  {footer_html}
</div>
</body>
</html>"""


# ── Plain text fallback ────────────────────────────────────────────────────────

def build_text_body(title: str, sections: list[dict[str, str]], sources: list[str], brand_name: str = "TNQ TIMES", **_) -> str:
    lines = [brand_name, "=" * 68, f"STM PUBLISHING MARKET DIGEST · Week of {today_str()}", "-" * 68, title, ""]
    for s in sections:
        lines += [f"▸ {s['question_short'].upper()}", ""]
        max_b = MAX_DEAL_BULLETS if "deal" in s["question_short"].lower() else MAX_BULLETS
        bullets = _condense_answer(s["answer"], max_bullets=max_b)
        for i, b in enumerate(bullets, 1): lines.append(f"  {i}. {b}")
        lines += ["", ""]
    lines.append(f"Sources: {' · '.join(_format_sources(sources))}")
    return "\n".join(lines).strip() + "\n"


# ── Email dispatch ─────────────────────────────────────────────────────────────

def send_email(cfg: dict[str, Any], subject: str, html_body: str, text_body: str) -> None:
    ec = cfg["email"]
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = ec["sender_email"]
    msg["To"] = ", ".join(ec["recipients"])
    msg.attach(MIMEText(text_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))
    if ec.get("use_ssl", True):
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL(ec["smtp_host"], ec["smtp_port"], context=ctx) as srv:
            srv.login(ec["sender_email"], ec["sender_password"])
            srv.sendmail(ec["sender_email"], ec["recipients"], msg.as_string())
    else:
        with smtplib.SMTP(ec["smtp_host"], ec["smtp_port"]) as srv:
            srv.starttls(); srv.login(ec["sender_email"], ec["sender_password"])
            srv.sendmail(ec["sender_email"], ec["recipients"], msg.as_string())
    log.info("✅  Email sent to: %s", ", ".join(ec["recipients"]))


# ── Virtual display ────────────────────────────────────────────────────────────

class _XvfbDisplay:
    def __init__(self):
        self._proc = None; self._display = None
        import os, sys
        self._needed = sys.platform == "linux" and not os.environ.get("DISPLAY")

    def __enter__(self) -> dict:
        import os, shutil, subprocess, time
        if not self._needed: return {}
        if not shutil.which("Xvfb"): raise SystemExit("❌  No $DISPLAY and Xvfb not installed. Run: sudo apt install xvfb")
        for n in range(20, 100):
            if not os.path.exists(f"/tmp/.X{n}-lock"): self._display = f":{n}"; break
        else: self._display = ":20"
        log.info("🖥️   Starting Xvfb %s …", self._display)
        self._proc = subprocess.Popen(
            ["Xvfb", self._display, "-screen", "0", "1280x900x24", "-ac", "+extension", "GLX", "+render", "-noreset"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        time.sleep(1.5); os.environ["DISPLAY"] = self._display
        return {"DISPLAY": self._display}

    def __exit__(self, *_):
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try: self._proc.wait(timeout=5)
            except Exception: self._proc.kill()


# ── Main workflow ──────────────────────────────────────────────────────────────

async def run_workflow(cfg: dict[str, Any], dry_run: bool = False, send_mail: bool = True) -> None:
    digest_parts: list[dict[str, str]] = []
    workflow_error: Optional[Exception] = None

    with _XvfbDisplay() as display_env:
        params = _mcp_server_params(cfg["mcp_server"], extra_env=display_env)
        try:
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    log.info("🔌  Connected to NotebookLM MCP server")
                    import shutil, os
                    is_headless = not os.environ.get("DISPLAY") and not shutil.which("Xvfb")
                    try:
                        await ensure_auth(session, force_reauth=cfg.get("auto_reauth", False),
                                          timeout_seconds=cfg.get("auth_timeout_seconds", 180),
                                          skip_browser_auth=cfg.get("skip_browser_auth", False),
                                          headless_mode=is_headless)
                    except RuntimeError as exc:
                        workflow_error = exc; return

                    notebook_id = await resolve_notebook(session, cfg)
                    if not notebook_id:
                        workflow_error = RuntimeError("Could not obtain a notebook id."); return
                    await call_tool(session, "select_notebook", notebook_id=notebook_id)
                    log.info("✅  Selected notebook: %s", notebook_id)

                    for idx, question in enumerate(cfg["questions"], 1):
                        log.info("❓  Asking question %d/%d …", idx, len(cfg["questions"]))
                        wait = cfg.get("answer_wait_seconds", 400)
                        try:
                            answer_payload = await asyncio.wait_for(
                                call_tool(session, "ask_question", question=question, notebook_id=notebook_id),
                                timeout=wait,
                            )
                        except asyncio.TimeoutError:
                            # Do NOT retry — retrying fires a second browser session while the
                            # first is still running, causing multiple simultaneous sessions that
                            # fight each other and the loop never completes.
                            # If this keeps timing out, increase answer_wait_seconds in config.json.
                            log.warning(
                                "⏱  Question %d timed out after %ds — skipping. "
                                "Increase answer_wait_seconds in config.json if this keeps happening.",
                                idx, wait,
                            )
                            continue
                        answer = extract_content_text(answer_payload) or str(answer_payload or "")
                        labels = cfg.get("question_labels", [])
                        short_q = labels[idx - 1] if idx - 1 < len(labels) else question[:80]
                        digest_parts.append({"question_short": short_q, "question_full": question, "answer": answer})
                        log.info("💬  Answer captured (%d chars)", len(answer))

                    if cfg.get("cleanup_notebook_after") and notebook_id:
                        try: await call_tool(session, "remove_notebook", notebook_id=notebook_id)
                        except Exception as exc: log.warning("Could not remove notebook: %s", exc)

        except Exception as exc:
            workflow_error = RuntimeError(f"MCP transport error: {exc}")

    if workflow_error: raise workflow_error
    if not digest_parts: log.error("No digest content collected — aborting."); return

    title = render("STM Publishing Market Digest — {date}")
    email_cfg = cfg["email"]
    html_body = build_html_email(title=title, sections=digest_parts, sources=cfg.get("news_websites", []),
                                 brand_name=email_cfg.get("brand_name", "TNQ TIMES"))
    text_body = build_text_body(title=title, sections=digest_parts, sources=cfg.get("news_websites", []),
                                brand_name=email_cfg.get("brand_name", "TNQ TIMES"))

    out_file = Path(render(cfg.get("output_file", "stm_publishing_digest_{date}.md")))
    out_file.write_text(text_body, encoding="utf-8")
    log.info("💾  Saved to %s", out_file)

    if dry_run: print("\n" + text_body); return
    if send_mail:
        if not email_cfg.get("sender_password"):
            raise SystemExit("❌  SMTP password missing. Use --dry-run or --skip-email.")
        send_email(cfg, render(email_cfg["subject"]), html_body, text_body)


# ── CLI ────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="STM digest via NotebookLM MCP — Material Design 3")
    parser.add_argument("--reauth", action="store_true")
    parser.add_argument("--config", help="Path to config JSON")
    parser.add_argument("--notebook-id", help="Force a specific notebook id or URL")
    parser.add_argument("--dry-run", action="store_true", help="Print digest; skip email")
    parser.add_argument("--skip-email", action="store_true", help="Save to file only")
    args = parser.parse_args()
    cfg = load_config(args.config)
    if args.notebook_id: cfg["notebook_id"] = _coerce_notebook_id(args.notebook_id)
    if args.reauth: cfg["auto_reauth"] = True
    asyncio.run(run_workflow(cfg, dry_run=args.dry_run, send_mail=not args.skip_email))

if __name__ == "__main__":
    main()