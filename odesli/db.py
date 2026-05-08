"""SQLite database for cross-platform artist & track IDs."""
import sqlite3
import time
from pathlib import Path

DEFAULT_DB = Path.home() / ".odesli" / "music.db"


def get_connection(db_path: Path = DEFAULT_DB) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    _init(conn)
    return conn


def _init(conn: sqlite3.Connection):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS artists (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT    NOT NULL,
            mbid       TEXT    UNIQUE,
            created_at INTEGER DEFAULT (strftime('%s','now')),
            updated_at INTEGER DEFAULT (strftime('%s','now'))
        );

        CREATE TABLE IF NOT EXISTS artist_platforms (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            artist_id  INTEGER NOT NULL REFERENCES artists(id) ON DELETE CASCADE,
            platform   TEXT    NOT NULL,
            platform_id TEXT,
            url        TEXT,
            UNIQUE(artist_id, platform)
        );

        CREATE INDEX IF NOT EXISTS idx_artist_platforms_platform
            ON artist_platforms(platform, platform_id);

        CREATE TABLE IF NOT EXISTS tracks (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            title      TEXT,
            artist     TEXT,
            page_url   TEXT,
            created_at INTEGER DEFAULT (strftime('%s','now'))
        );

        CREATE TABLE IF NOT EXISTS track_platforms (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            track_id   INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
            platform   TEXT    NOT NULL,
            platform_id TEXT,
            url        TEXT,
            UNIQUE(track_id, platform)
        );
    """)
    conn.commit()


# ── Artists ──────────────────────────────────────────────────────────────────

def upsert_artist(conn: sqlite3.Connection, name: str, mbid: str,
                  platforms: list[dict]) -> int:
    """Insert or update artist + all platform IDs. Returns artist.id."""
    now = int(time.time())

    cur = conn.execute(
        "SELECT id FROM artists WHERE mbid = ?", (mbid,)
    )
    row = cur.fetchone()

    if row:
        artist_id = row["id"]
        conn.execute(
            "UPDATE artists SET name=?, updated_at=? WHERE id=?",
            (name, now, artist_id)
        )
    else:
        cur = conn.execute(
            "INSERT INTO artists (name, mbid, updated_at) VALUES (?,?,?)",
            (name, mbid, now)
        )
        artist_id = cur.lastrowid

    for p in platforms:
        platform = p.get("platform", "")
        pid      = p.get("id", "") or ""
        url      = p.get("url", "") or ""
        if not platform or platform == "Other":
            continue
        conn.execute("""
            INSERT INTO artist_platforms (artist_id, platform, platform_id, url)
            VALUES (?,?,?,?)
            ON CONFLICT(artist_id, platform) DO UPDATE SET
                platform_id = excluded.platform_id,
                url         = excluded.url
        """, (artist_id, platform, pid, url))

    conn.commit()
    return artist_id


def get_artist_by_platform(conn: sqlite3.Connection,
                            platform: str, platform_id: str) -> dict | None:
    cur = conn.execute("""
        SELECT a.id, a.name, a.mbid, ap.platform, ap.platform_id, ap.url
        FROM artists a
        JOIN artist_platforms ap ON ap.artist_id = a.id
        WHERE ap.platform = ? AND ap.platform_id = ?
    """, (platform, platform_id))
    row = cur.fetchone()
    return dict(row) if row else None


def get_artist_platforms(conn: sqlite3.Connection, artist_id: int) -> list[dict]:
    cur = conn.execute("""
        SELECT platform, platform_id, url
        FROM artist_platforms
        WHERE artist_id = ?
        ORDER BY platform
    """, (artist_id,))
    return [dict(r) for r in cur.fetchall()]


def search_artists(conn: sqlite3.Connection, query: str) -> list[dict]:
    cur = conn.execute(
        "SELECT id, name, mbid, updated_at FROM artists WHERE name LIKE ? ORDER BY name",
        (f"%{query}%",)
    )
    return [dict(r) for r in cur.fetchall()]


# ── Tracks ───────────────────────────────────────────────────────────────────

def upsert_track(conn: sqlite3.Connection, title: str, artist: str,
                 page_url: str, platforms: list[dict]) -> int:
    """Insert track + platform IDs. Returns track.id."""
    cur = conn.execute(
        "SELECT id FROM tracks WHERE page_url = ?", (page_url,)
    )
    row = cur.fetchone()

    if row:
        track_id = row["id"]
    else:
        cur = conn.execute(
            "INSERT INTO tracks (title, artist, page_url) VALUES (?,?,?)",
            (title, artist, page_url)
        )
        track_id = cur.lastrowid

    for p in platforms:
        platform = p.get("platform", "")
        pid      = p.get("id", "") or ""
        url      = p.get("url", "") or ""
        if not platform:
            continue
        conn.execute("""
            INSERT INTO track_platforms (track_id, platform, platform_id, url)
            VALUES (?,?,?,?)
            ON CONFLICT(track_id, platform) DO UPDATE SET
                platform_id = excluded.platform_id,
                url         = excluded.url
        """, (track_id, platform, pid, url))

    conn.commit()
    return track_id
