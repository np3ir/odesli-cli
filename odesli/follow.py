"""Follow artists on TIDAL, Spotify and Deezer."""
import json
import time
import urllib.request
import urllib.parse
from pathlib import Path

from . import tokens as _tokens

# ── TIDAL ─────────────────────────────────────────────────────────────────────

def _tidal_token_and_user() -> tuple[str, str] | tuple[None, None]:
    auth_file = Path.home() / ".tiddl" / "auth.json"
    if not auth_file.exists():
        return None, None
    try:
        data = json.loads(auth_file.read_text())
        return data.get("token"), str(data.get("user_id", ""))
    except Exception:
        return None, None


def tidal_follow(artist_id: str) -> bool:
    token, user_id = _tidal_token_and_user()
    if not token or not user_id:
        raise RuntimeError("TIDAL: no hay token en ~/.tiddl/auth.json")

    url  = f"https://api.tidal.com/v1/users/{user_id}/favorites/artists"
    body = urllib.parse.urlencode({"artistId": artist_id}).encode()
    req  = urllib.request.Request(
        url, data=body, method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type":  "application/x-www-form-urlencoded",
            "User-Agent":    "Mozilla/5.0 Chrome/120 Safari/537.36",
            "Origin":        "https://listen.tidal.com",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status in (200, 201)
    except urllib.error.HTTPError as e:
        if e.code == 409:
            return True  # already following
        raise


# ── Spotify ───────────────────────────────────────────────────────────────────

def spotify_follow(artist_ids: list[str]) -> bool:
    from . import auth as _auth
    token = _auth.get_spotify_token()
    if not token:
        raise RuntimeError("Spotify: no autenticado. Corre: odesli login spotify")

    # Max 50 IDs per request
    for i in range(0, len(artist_ids), 50):
        chunk = artist_ids[i:i+50]
        url   = "https://api.spotify.com/v1/me/following?type=artist&ids=" + ",".join(chunk)
        req   = urllib.request.Request(
            url, data=b"", method="PUT",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type":  "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            pass  # 204 No Content = success
    return True


# ── Deezer ────────────────────────────────────────────────────────────────────

def deezer_follow(artist_id: str) -> bool:
    token = _tokens.get("deezer", {}).get("access_token") if _tokens.get("deezer") else None
    if not token:
        raise RuntimeError("Deezer: no autenticado. Corre: odesli login deezer")

    url  = f"https://api.deezer.com/user/me/artists"
    body = urllib.parse.urlencode({
        "artist_id":    artist_id,
        "access_token": token,
        "request_method": "POST",
    }).encode()
    req  = urllib.request.Request(url, data=body, method="POST",
                                   headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read())
            return bool(data)
    except urllib.error.HTTPError as e:
        if e.code in (200, 201):
            return True
        raise
