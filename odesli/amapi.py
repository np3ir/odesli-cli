"""Apple Music API direct search for artist IDs."""
import sys
import re
from pathlib import Path

# Bootstrap gamdl from OrpheusDL
GAMDL_PATH = Path("C:/OrpheusDL/modules/applemusic/gamdl")
if str(GAMDL_PATH) not in sys.path:
    sys.path.insert(0, str(GAMDL_PATH))

_api = None


def _get_api():
    global _api
    if _api is not None:
        return _api
    try:
        from gamdl.apple_music_api import AppleMusicApi
        cookies = Path("C:/OrpheusDL/config/cookies.txt")
        if cookies.exists():
            _api = AppleMusicApi(cookies_path=cookies, language="en-US")
    except Exception:
        pass
    return _api


def search_artist(name: str, limit: int = 5) -> list[dict]:
    """
    Search Apple Music catalog for an artist by name.
    Returns list of {apple_id, name, url, genres}.
    """
    api = _get_api()
    if not api:
        return []
    try:
        resp = api.session.get(
            "https://amp-api.music.apple.com/v1/catalog/us/search",
            params={"types": "artists", "term": name, "limit": limit, "l": "en-US"}
        )
        if resp.status_code != 200:
            return []
        results = resp.json().get("results", {}).get("artists", {}).get("data", [])
        return [
            {
                "apple_id": r["id"],
                "name":     r["attributes"].get("name", ""),
                "url":      r["attributes"].get("url", ""),
                "genres":   r["attributes"].get("genreNames", []),
            }
            for r in results
        ]
    except Exception:
        return []


def find_best_match(name: str) -> dict | None:
    """
    Search Apple Music and return the best matching artist.
    Exact name match wins; falls back to first result.
    """
    results = search_artist(name, limit=5)
    if not results:
        return None
    name_lower = name.lower().strip()
    for r in results:
        if r["name"].lower().strip() == name_lower:
            return r
    return results[0]
