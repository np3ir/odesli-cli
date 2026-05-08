"""MusicBrainz lookups via musicbrainzngs library."""
import time
import musicbrainzngs

musicbrainzngs.set_useragent("odesli-cli", "0.1.0", "np3ir@github")
musicbrainzngs.set_rate_limit(limit_or_interval=1.0, new_requests=1)

# URL patterns → platform name + ID extractor
PLATFORM_PATTERNS = [
    ("Spotify",         "open.spotify.com/artist/"),
    ("TIDAL",           "tidal.com/artist/"),
    ("Deezer",          "deezer.com/artist/"),
    ("Apple Music",     "music.apple.com"),
    ("iTunes",          "itunes.apple.com"),
    ("YouTube Music",   "music.youtube.com/channel/"),
    ("YouTube",         "youtube.com/channel/"),
    ("SoundCloud",      "soundcloud.com/"),
    ("Discogs",         "discogs.com/artist/"),
    ("Wikidata",        "wikidata.org/wiki/"),
    ("AllMusic",        "allmusic.com/artist/"),
    ("Last.fm",         "last.fm/music/"),
    ("Bandcamp",        "bandcamp.com"),
    ("Instagram",       "instagram.com/"),
    ("Twitter",         "twitter.com/"),
    ("Facebook",        "facebook.com/"),
]


def _extract_apple_id(url: str) -> str:
    """
    Extract numeric artist ID from Apple Music / iTunes URLs.
    https://music.apple.com/us/artist/name/123456  → '123456'
    https://itunes.apple.com/us/artist/name/id123456 → '123456'
    """
    path = url.split("?")[0].rstrip("/")
    segments = [s for s in path.split("/") if s]
    # Last numeric segment wins
    for seg in reversed(segments):
        clean = seg.lstrip("id")
        if clean.isdigit():
            return clean
    # Fallback: last segment
    return segments[-1] if segments else url


def parse_platform_urls(urls: list[str]) -> list[dict]:
    """Map raw URLs to {platform, id, url} dicts."""
    results = []
    for url in urls:
        for platform, pattern in PLATFORM_PATTERNS:
            if pattern in url:
                try:
                    if platform in ("Apple Music", "iTunes"):
                        id_ = _extract_apple_id(url)
                    else:
                        after = url.split(pattern, 1)[1].strip("/").split("?")[0].split("/")[0]
                        id_ = after if after else url
                except Exception:
                    id_ = url
                results.append({"platform": platform, "id": id_, "url": url})
                break
        else:
            results.append({"platform": "Other", "id": "", "url": url})
    return results


def _extract_urls_from_artist(artist: dict) -> list[str]:
    """Extract all URL strings from an artist dict's relations."""
    urls = []
    for rel in artist.get("url-relation-list", []):
        url = rel.get("target", "") or rel.get("url", {}).get("resource", "")
        if url:
            urls.append(url)
    return urls


PLATFORM_URLS = {
    "spotify":    "https://open.spotify.com/artist/{}",
    "deezer":     "https://www.deezer.com/artist/{}",
    "tidal":      "https://tidal.com/artist/{}",
    "apple":      "https://music.apple.com/artist/{}",
    "youtube":    "https://www.youtube.com/channel/{}",
    "soundcloud": "https://soundcloud.com/{}",
    "discogs":    "https://www.discogs.com/artist/{}",
}


def lookup_by_platform_url(url: str) -> tuple[dict | None, list[dict]]:
    """
    Given any streaming platform URL, find the MusicBrainz artist
    and return all linked platform IDs.
    Works for Spotify, Deezer, TIDAL, Apple Music, YouTube, etc.
    """
    try:
        result = musicbrainzngs.browse_urls(resource=url, includes=["artist-rels"])
    except musicbrainzngs.ResponseError:
        return None, []
    except musicbrainzngs.NetworkError:
        raise

    url_data = result.get("url", {})
    for rel in url_data.get("artist-relation-list", []):
        mbid = rel.get("artist", {}).get("id")
        if not mbid:
            continue
        try:
            artist    = musicbrainzngs.get_artist_by_id(mbid, includes=["url-rels"])["artist"]
            urls      = _extract_urls_from_artist(artist)
            platforms = parse_platform_urls(urls)
            return artist, platforms
        except (musicbrainzngs.ResponseError, musicbrainzngs.NetworkError):
            return None, []

    return None, []


def lookup_by_tidal_id(tidal_id: str) -> tuple[dict | None, list[dict]]:
    """
    Direct TIDAL URL → MusicBrainz lookup via browse_urls.
    1 req: browse URL → artist MBID
    1 req: get_artist_by_id with url-rels → all platform IDs
    """
    tidal_url = f"https://tidal.com/artist/{tidal_id}"
    try:
        result = musicbrainzngs.browse_urls(resource=tidal_url, includes=["artist-rels"])
    except musicbrainzngs.ResponseError:
        return None, []
    except musicbrainzngs.NetworkError:
        raise  # let caller handle network issues

    url_data = result.get("url", {})
    for rel in url_data.get("artist-relation-list", []):
        mbid = rel.get("artist", {}).get("id")
        if not mbid:
            continue
        try:
            artist    = musicbrainzngs.get_artist_by_id(mbid, includes=["url-rels"])["artist"]
            urls      = _extract_urls_from_artist(artist)
            platforms = parse_platform_urls(urls)
            return artist, platforms
        except (musicbrainzngs.ResponseError, musicbrainzngs.NetworkError):
            return None, []

    return None, []


def lookup_artist(name: str, tidal_id: str = None) -> tuple[dict | None, list[dict]]:
    """
    Search by name → verify TIDAL URL → get all platform IDs.
    If tidal_id provided, ONLY returns a match if the TIDAL URL matches exactly.
    """
    try:
        result = musicbrainzngs.search_artists(artist=name, limit=10)
    except (musicbrainzngs.ResponseError, musicbrainzngs.NetworkError):
        return None, []

    candidates = result.get("artist-list", [])
    if not candidates:
        return None, []

    if tidal_id:
        tidal_str = str(tidal_id)
        for candidate in candidates:
            mbid = candidate.get("id", "")
            if not mbid:
                continue
            try:
                artist = musicbrainzngs.get_artist_by_id(mbid, includes=["url-rels"])["artist"]
                urls   = _extract_urls_from_artist(artist)
                for url in urls:
                    if "tidal.com/artist/" in url and url.rstrip("/").endswith(tidal_str):
                        return artist, parse_platform_urls(urls)
            except (musicbrainzngs.ResponseError, musicbrainzngs.NetworkError):
                continue
        return None, []

    # No tidal_id — best score match
    best = max(candidates, key=lambda a: int(a.get("ext:score", 0)))
    mbid = best.get("id", "")
    if not mbid:
        return best, []

    try:
        artist    = musicbrainzngs.get_artist_by_id(mbid, includes=["url-rels"])["artist"]
        platforms = parse_platform_urls(_extract_urls_from_artist(artist))
        return artist, platforms
    except (musicbrainzngs.ResponseError, musicbrainzngs.NetworkError):
        return best, []
