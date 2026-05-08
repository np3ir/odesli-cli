"""Songlink/Odesli API — track & album cross-platform lookup."""
import json
import urllib.request
import urllib.parse

API = "https://api.song.link/v1-alpha.1/links"

PLATFORM_NAMES = {
    "spotify":      "Spotify",
    "tidal":        "TIDAL",
    "appleMusic":   "Apple Music",
    "itunes":       "iTunes",
    "youtube":      "YouTube",
    "youtubeMusic": "YouTube Music",
    "deezer":       "Deezer",
    "amazonMusic":  "Amazon Music",
    "amazonStore":  "Amazon Store",
    "soundcloud":   "SoundCloud",
    "napster":      "Napster",
    "yandex":       "Yandex Music",
    "pandora":      "Pandora",
}


def lookup_url(url: str, country: str = "US", key: str = None) -> dict:
    params = {"url": url, "userCountry": country}
    if key:
        params["key"] = key
    return _request(params)


def lookup_id(platform: str, type_: str, id_: str, country: str = "US", key: str = None) -> dict:
    params = {"platform": platform, "type": type_, "id": str(id_), "userCountry": country}
    if key:
        params["key"] = key
    return _request(params)


def _request(params: dict) -> dict:
    url = f"{API}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "odesli-cli/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def parse_results(data: dict) -> list[dict]:
    """Returns list of {platform, name, id, url} dicts."""
    entities      = data.get("entitiesByUniqueId", {})
    links_by_plat = data.get("linksByPlatform", {})
    results = []
    for plat_key, plat_data in links_by_plat.items():
        unique_id = plat_data.get("entityUniqueId", "")
        entity    = entities.get(unique_id, {})
        results.append({
            "platform": plat_key,
            "name":     PLATFORM_NAMES.get(plat_key, plat_key),
            "id":       entity.get("id", ""),
            "url":      plat_data.get("url", ""),
            "title":    entity.get("title", ""),
            "artist":   entity.get("artistName", ""),
        })
    return results
