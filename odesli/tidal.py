"""TIDAL artist name lookup — uses tiddl auth if available."""
import json
import time
import urllib.request
import urllib.error
from pathlib import Path


def _auth_file() -> Path:
    return Path.home() / ".tiddl" / "auth.json"


def _get_tiddl_token() -> str | None:
    try:
        data = json.loads(_auth_file().read_text())
        return data.get("token")
    except Exception:
        return None


def _token_expires_in() -> float:
    """Returns seconds until token expiry, or 0 if expired/unknown."""
    try:
        data  = json.loads(_auth_file().read_text())
        exp   = data.get("expires_at", 0)
        return max(0.0, exp - time.time())
    except Exception:
        return 0.0


def _refresh_token() -> str | None:
    """Trigger tiddl auto-refresh via CDP. Returns new token or None."""
    try:
        import asyncio
        from tiddl.cli.commands.web_login import auto_refresh_if_needed
        asyncio.run(auto_refresh_if_needed(threshold_minutes=60))
        return _get_tiddl_token()
    except Exception:
        return None


def _fetch_artist(tidal_id: str | int, token: str) -> tuple[str | None, int]:
    """Returns (name, http_status). name is None on failure."""
    url = f"https://api.tidal.com/v1/artists/{tidal_id}?countryCode=US"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "User-Agent":    "Mozilla/5.0 Chrome/120 Safari/537.36",
    })
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read())
            return data.get("name"), 200
    except urllib.error.HTTPError as e:
        return None, e.code
    except Exception:
        return None, 0


def get_artist_name(tidal_id: str | int) -> str | None:
    """
    Resolve a TIDAL artist ID to a name.
    Handles token expiry by refreshing via tiddl CDP auto-refresh.
    Returns name or None (None = artist not found or unrecoverable error).
    """
    # Proactive refresh if token expires in < 5 min
    if _token_expires_in() < 300:
        token = _refresh_token()
    else:
        token = _get_tiddl_token()

    if not token:
        return None

    name, status = _fetch_artist(tidal_id, token)

    if status == 200:
        return name

    if status == 401:
        # Token rejected — force refresh and retry once
        token = _refresh_token()
        if token:
            name, status = _fetch_artist(tidal_id, token)
            if status == 200:
                return name

    if status == 404:
        return None  # artist genuinely not found

    return None
