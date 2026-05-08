"""odesli CLI — cross-platform music ID lookup + local database."""
import sys
import json
import argparse
from pathlib import Path

import sys, io
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from . import __version__
from . import musicbrainz, songlink, tidal, db as _db, follow as _follow, auth as _auth, tokens as _tokens


# ── Output helpers ────────────────────────────────────────────────────────────

def _print_artist(artist_info: dict, platforms: list[dict], ids_only: bool):
    name   = artist_info.get("name", "?")
    mbid   = artist_info.get("id", "")
    country= artist_info.get("country", "")
    score  = artist_info.get("score", "")
    disambiguation = artist_info.get("disambiguation", "")

    label = name
    if disambiguation:
        label += f" ({disambiguation})"
    if country:
        label += f" [{country}]"
    print(f"\n  {label}")
    if score:
        print(f"  MusicBrainz score: {score}%\n")

    if ids_only:
        print(f"{'Platform':<20} {'ID'}")
        print("-" * 60)
        print(f"{'MusicBrainz':<20} {mbid}")
        for p in platforms:
            if p["platform"] != "Other":
                print(f"{p['platform']:<20} {p['id']}")
    else:
        print(f"{'Platform':<20} {'ID':<35} URL")
        print("-" * 100)
        print(f"{'MusicBrainz':<20} {mbid:<35} https://musicbrainz.org/artist/{mbid}")
        for p in platforms:
            url = p.get("url", "")
            id_ = p.get("id", "") or "-"
            print(f"{p['platform']:<20} {id_:<35} {url}")
    print()


def _print_track(data: dict, ids_only: bool):
    results = songlink.parse_results(data)
    if not results:
        print("  Sin resultados.")
        return

    first = next((r for r in results if r["title"]), results[0])
    print(f"\n  {first['artist']} — {first['title']}")
    print(f"  {data.get('pageUrl', '')}\n")

    if ids_only:
        print(f"{'Platform':<20} {'ID'}")
        print("-" * 55)
        for r in results:
            print(f"{r['name']:<20} {r['id']}")
    else:
        print(f"{'Platform':<20} {'ID':<32} URL")
        print("-" * 100)
        for r in results:
            print(f"{r['name']:<20} {r['id']:<32} {r['url']}")
    print()


# ── Commands ──────────────────────────────────────────────────────────────────

def _lookup_one_artist(tidal_id: str, name: str, args, conn) -> bool:
    """Resolve + lookup + save a single artist. Returns True on success."""
    if tidal_id and not name:
        resolved = tidal.get_artist_name(tidal_id)
        if resolved:
            name = resolved
        else:
            expires_in = tidal._token_expires_in()
            if expires_in < 60:
                print(f"  [{tidal_id}] Token TIDAL expirado — corre 'tidmon web-login' o 'tiddl auth web-login'")
            else:
                print(f"  [{tidal_id}] No encontrado en TIDAL (404) — omitido.")
            return False

    artist_info, platforms = musicbrainz.lookup_artist(name, tidal_id=tidal_id)
    if not artist_info:
        print(f"  [{tidal_id or name}] No encontrado en MusicBrainz — omitido.")
        return False

    # If MusicBrainz didn't return an Apple Music ID, search Apple Music directly
    has_apple = any(p.get("platform") in ("Apple Music", "iTunes") and
                    any(c.isdigit() for c in str(p.get("id", "")))
                    for p in platforms)
    if not has_apple and name:
        from . import amapi
        match = amapi.find_best_match(artist_info.get("name", name))
        if match:
            platforms = [p for p in platforms
                         if p.get("platform") not in ("Apple Music", "iTunes")]
            platforms.append({
                "platform": "Apple Music",
                "id":       match["apple_id"],
                "url":      match["url"],
            })
            print(f"  [Apple Music] Found via direct search: {match['name']} ({match['apple_id']})")

    _print_artist(artist_info, platforms, args.ids_only)

    if not args.no_save:
        artist_db_id = _db.upsert_artist(
            conn,
            name     = artist_info.get("name", name),
            mbid     = artist_info.get("id", ""),
            platforms= platforms,
        )
        print(f"  Guardado en DB (artist.id={artist_db_id})")

    return True


def _checkpoint_path(file_path: Path, prefix: str = "") -> Path:
    return Path.home() / ".odesli" / f"checkpoint_{prefix}{file_path.stem}.txt"


def _load_checkpoint(file_path: Path, prefix: str = "") -> int:
    cp = _checkpoint_path(file_path, prefix)
    if cp.exists():
        try:
            return int(cp.read_text().strip())
        except Exception:
            pass
    return 0


def _save_checkpoint(file_path: Path, line: int, prefix: str = ""):
    cp = _checkpoint_path(file_path, prefix)
    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_text(str(line))


def _clear_checkpoint(file_path: Path, prefix: str = ""):
    cp = _checkpoint_path(file_path, prefix)
    if cp.exists():
        cp.unlink()


def _load_csv(path: Path) -> list[tuple[str, str]]:
    """
    Lee CSV/TSV con columnas: Artist ID, Column1, Artist Name, URL.
    Devuelve lista de (tidal_id, artist_name). Sin llamadas a API.
    """
    import csv
    for enc in ("utf-8-sig", "utf-8", "latin-1", "cp1252"):
        try:
            content = path.read_text(encoding=enc)
            break
        except (UnicodeDecodeError, LookupError):
            continue
    else:
        content = path.read_text(encoding="latin-1", errors="replace")
    delim = "\t" if content.count("\t") > content.count(",") else ","
    rows  = []
    reader = csv.reader(content.splitlines(), delimiter=delim)
    headers = None
    for parts in reader:
        if not parts:
            continue
        if headers is None:
            # Detect header row by looking for known column names
            norm = [p.strip().upper() for p in parts]
            if any(h in norm for h in ("TIDAL ID", "TIDAL_ID", "ARTIST NAME", "ARTIST_NAME")):
                headers = norm
                continue
            # Fallback: first col numeric = data, use positional (tidal_id, _, name)
            if parts[0].strip().isdigit():
                rows.append((parts[0].strip(), parts[2].strip() if len(parts) > 2 else ""))
            continue
        # Header-based parsing
        def _col(names):
            for n in names:
                if n in headers:
                    idx = headers.index(n)
                    return parts[idx].strip() if idx < len(parts) else ""
            return ""
        tidal_id = _col(["TIDAL ID", "TIDAL_ID", "TIDALID"])
        name     = _col(["ARTIST NAME", "ARTIST_NAME", "ARTISTNAME", "NAME"])
        if tidal_id and tidal_id.lstrip("-").isdigit():
            rows.append((tidal_id, name))
    return rows


def cmd_artist(args):
    conn = _db.get_connection(_db_path(args)) if not args.no_save else None

    # ── Bulk mode CSV (nombre ya incluido — sin llamar a TIDAL API) ──
    if args.from_csv:
        path = Path(args.from_csv)
        if not path.exists():
            print(f"  Archivo no encontrado: {path}")
            sys.exit(1)

        rows      = _load_csv(path)
        total     = len(rows)
        if getattr(args, "reset", False):
            _clear_checkpoint(path, "csv_")
        resume_at = _load_checkpoint(path, "csv_")

        if resume_at > 0:
            print(f"\n  Reanudando desde {resume_at + 1} de {total} (sin API TIDAL)...")
        else:
            print(f"\n  Procesando {total} artistas desde {path.name} (sin API TIDAL)...\n")

        ok = skipped = already = 0

        try:
            for i, (tidal_id, name) in enumerate(rows, 1):
                if i <= resume_at:
                    continue

                # Dedup — ya en DB?
                if conn:
                    existing = _db.get_artist_by_platform(conn, "TIDAL", tidal_id)
                    if existing:
                        print(f"  [{i}/{total}] {tidal_id} -- ya en DB ({existing['name']})")
                        already += 1
                        _save_checkpoint(path, i, "csv_")
                        continue

                print(f"  [{i}/{total}] {name} ({tidal_id})")

                if not name:
                    print(f"  Sin nombre -- omitido.")
                    skipped += 1
                    _save_checkpoint(path, i, "csv_")
                    continue

                try:
                    # Primary: direct TIDAL URL lookup via MusicBrainz
                    artist_info, platforms = musicbrainz.lookup_by_tidal_id(tidal_id)
                    if not artist_info:
                        # Fallback: search by name + verify TIDAL URL
                        artist_info, platforms = musicbrainz.lookup_artist(name, tidal_id=tidal_id)

                    if artist_info:
                        # Supplement with Apple Music direct search if MB has no valid Apple ID
                        from . import amapi as _amapi
                        has_apple = any(
                            p.get("platform") in ("Apple Music", "iTunes") and
                            any(c.isdigit() for c in str(p.get("id", "")))
                            for p in platforms
                        )
                        if not has_apple:
                            match = _amapi.find_best_match(artist_info.get("name", name))
                            if match:
                                platforms = [p for p in platforms
                                             if p.get("platform") not in ("Apple Music", "iTunes")]
                                platforms.append({
                                    "platform": "Apple Music",
                                    "id":       match["apple_id"],
                                    "url":      match["url"],
                                })
                                print(f"  [Apple Music] {match['name']} ({match['apple_id']})")
                    else:
                        # MusicBrainz failed entirely — try Apple Music direct search only
                        from . import amapi as _amapi
                        match = _amapi.find_best_match(name)
                        if match:
                            artist_info = {"name": match["name"], "id": ""}
                            platforms = [
                                {"platform": "Apple Music", "id": match["apple_id"], "url": match["url"]},
                                {"platform": "TIDAL", "id": tidal_id, "url": f"https://tidal.com/artist/{tidal_id}"},
                            ]
                            print(f"  [Apple Music directo] {match['name']} ({match['apple_id']})")

                    if not artist_info:
                        print(f"  No encontrado en MusicBrainz ni Apple Music.")
                        skipped += 1
                    else:
                        _print_artist(artist_info, platforms, args.ids_only)
                        if conn:
                            artist_db_id = _db.upsert_artist(
                                conn,
                                name      = artist_info.get("name", name),
                                mbid      = artist_info.get("id", ""),
                                platforms = platforms,
                            )
                            print(f"  Guardado (artist.id={artist_db_id})")
                        ok += 1
                except musicbrainz.musicbrainzngs.NetworkError as e:
                    print(f"  [Red] {e} -- reintentando en 10s...")
                    time.sleep(10)
                    skipped += 1
                except Exception as e:
                    print(f"  Error: {e} -- omitido.")
                    skipped += 1

                _save_checkpoint(path, i, "csv_")

        except KeyboardInterrupt:
            print(f"\n  Interrumpido en [{i}/{total}]. Checkpoint guardado.")
            if conn:
                conn.close()
            return

        _clear_checkpoint(path, "csv_")
        print(f"\n  Completado: {ok} nuevos, {already} ya en DB, {skipped} omitidos de {total}.")
        if conn:
            conn.close()
        return

    # ── Bulk mode: --from-file ──
    if args.from_file:
        path = Path(args.from_file)
        if not path.exists():
            print(f"  Archivo no encontrado: {path}")
            sys.exit(1)

        ids = [l.strip() for l in path.read_text(encoding="utf-8").splitlines()
               if l.strip() and not l.startswith("#")]

        # Filter out non-numeric headers (e.g. "Artist ID")
        ids = [x for x in ids if x.lstrip("-").isdigit()]

        total     = len(ids)
        resume_at = _load_checkpoint(path)
        if resume_at > 0:
            print(f"\n  Reanudando desde línea {resume_at + 1} de {total}...")
        else:
            print(f"\n  Procesando {total} IDs desde {path.name}...\n")

        ok = skipped = already = 0

        try:
            for i, tidal_id in enumerate(ids, 1):
                if i <= resume_at:
                    continue  # already processed

                # ── Check if already in DB ──
                if conn:
                    existing = _db.get_artist_by_platform(conn, "TIDAL", tidal_id)
                    if existing:
                        print(f"  [{i}/{total}] {tidal_id} -- ya en DB ({existing['name']})")
                        already += 1
                        _save_checkpoint(path, i)
                        continue

                print(f"  [{i}/{total}] TIDAL ID: {tidal_id}")
                try:
                    success = _lookup_one_artist(tidal_id, None, args, conn)
                    if success:
                        ok += 1
                    else:
                        skipped += 1
                except Exception as e:
                    print(f"  [{tidal_id}] Error: {e} — omitido.")
                    skipped += 1

                _save_checkpoint(path, i)

        except KeyboardInterrupt:
            print(f"\n  Interrumpido en [{i}/{total}]. Checkpoint guardado — corre de nuevo para reanudar.")
            if conn:
                conn.close()
            return

        _clear_checkpoint(path)
        print(f"\n  Completado: {ok} nuevos, {already} ya en DB, {skipped} omitidos de {total} total.")
        if conn:
            conn.close()
        return

    # ── Single mode: reverse lookup by platform URL/ID ──
    reverse_url = None
    if args.url:
        reverse_url = args.url
    elif args.spotify_id:
        reverse_url = musicbrainz.PLATFORM_URLS["spotify"].format(args.spotify_id)
    elif args.deezer_id:
        reverse_url = musicbrainz.PLATFORM_URLS["deezer"].format(args.deezer_id)
    elif args.youtube_id:
        reverse_url = musicbrainz.PLATFORM_URLS["youtube"].format(args.youtube_id)

    if reverse_url:
        print(f"  Buscando por URL: {reverse_url}")
        artist_info, platforms = musicbrainz.lookup_by_platform_url(reverse_url)
        if not artist_info:
            print("  No encontrado en MusicBrainz.")
            sys.exit(1)
        if args.json:
            print(json.dumps({"artist": artist_info, "platforms": platforms},
                             indent=2, ensure_ascii=False))
            return
        _print_artist(artist_info, platforms, args.ids_only)
        if conn and not args.no_save:
            artist_db_id = _db.upsert_artist(
                conn,
                name      = artist_info.get("name", ""),
                mbid      = artist_info.get("id", ""),
                platforms = platforms,
            )
            print(f"  Guardado en DB (artist.id={artist_db_id})")
        if conn:
            conn.close()
        return

    # ── Single mode: by name or TIDAL ID ──
    if args.tidal_id:
        print(f"  Resolviendo TIDAL ID {args.tidal_id}...")
    name = args.name
    success = _lookup_one_artist(args.tidal_id, name, args, conn)
    if not success:
        sys.exit(1)

    if conn:
        conn.close()


def cmd_track(args):
    try:
        if args.url:
            data = songlink.lookup_url(args.url, args.country, args.key)
        else:
            data = songlink.lookup_id(args.platform, args.type_, args.id,
                                      args.country, args.key)
    except Exception as e:
        print(f"  Error: {e}")
        sys.exit(1)

    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return

    _print_track(data, args.ids_only)

    if not args.no_save:
        results  = songlink.parse_results(data)
        first    = next((r for r in results if r["title"]), results[0] if results else {})
        conn     = _db.get_connection(_db_path(args))
        track_id = _db.upsert_track(
            conn,
            title     = first.get("title", ""),
            artist    = first.get("artist", ""),
            page_url  = data.get("pageUrl", ""),
            platforms = results,
        )
        conn.close()
        print(f"  Guardado en DB (track.id={track_id})")


def cmd_db(args):
    conn = _db.get_connection(_db_path(args))

    if args.search:
        rows = _db.search_artists(conn, args.search)
        if not rows:
            print(f"  Sin resultados para '{args.search}'")
        else:
            print(f"\n  {'ID':<6} {'Nombre':<35} MBID")
            print("-" * 80)
            for r in rows:
                print(f"  {r['id']:<6} {r['name']:<35} {r['mbid']}")
            print()

    elif args.artist_id:
        platforms = _db.get_artist_platforms(conn, args.artist_id)
        cur = conn.execute("SELECT name, mbid FROM artists WHERE id=?", (args.artist_id,))
        row = cur.fetchone()
        if not row:
            print(f"  Artista {args.artist_id} no encontrado.")
        else:
            print(f"\n  {row['name']}  (MBID: {row['mbid']})\n")
            print(f"  {'Platform':<20} {'ID':<35} URL")
            print("-" * 100)
            for p in platforms:
                print(f"  {p['platform']:<20} {p['platform_id'] or '-':<35} {p['url']}")
            print()

    elif args.stats:
        cur = conn.execute("SELECT COUNT(*) as n FROM artists")
        na = cur.fetchone()["n"]
        cur = conn.execute("SELECT COUNT(*) as n FROM tracks")
        nt = cur.fetchone()["n"]
        cur = conn.execute("SELECT COUNT(*) as n FROM artist_platforms")
        nap = cur.fetchone()["n"]
        print(f"\n  Artistas: {na}  |  Tracks: {nt}  |  Platform links: {nap}\n")
        print(f"  DB: {_db_path(args)}")

    conn.close()


def cmd_login(args):
    if args.platform == "spotify":
        client_id     = args.client_id     or input("  Spotify Client ID: ").strip()
        client_secret = args.client_secret or input("  Spotify Client Secret: ").strip()
        _auth.spotify_login(client_id, client_secret)
        print("  Spotify autenticado.")

    elif args.platform == "deezer":
        app_id = args.app_id or input("  Deezer App ID: ").strip()
        secret = args.secret or input("  Deezer Secret: ").strip()
        _auth.deezer_login(app_id, secret)
        print("  Deezer autenticado.")

    elif args.platform == "status":
        sp = _tokens.get("spotify")
        dz = _tokens.get("deezer")
        td, uid = _follow._tidal_token_and_user()
        print(f"\n  TIDAL   : {'OK (user_id=' + uid + ')' if td else 'No autenticado'}")
        print(f"  Spotify : {'OK' if sp else 'No autenticado'}")
        print(f"  Deezer  : {'OK' if dz else 'No autenticado'}\n")


def cmd_follow(args):
    from pathlib import Path as _Path

    # Build list of TIDAL IDs
    if args.from_file:
        path = _Path(args.from_file)
        if not path.exists():
            print(f"  Archivo no encontrado: {path}"); sys.exit(1)
        tidal_ids = [l.strip() for l in path.read_text(encoding="utf-8").splitlines()
                     if l.strip() and not l.startswith("#")]
    elif args.tidal_id:
        tidal_ids = [args.tidal_id]
    else:
        print("  Usa --tidal-id o --from-file"); sys.exit(1)

    platforms = args.platforms or ["tidal", "spotify", "deezer"]
    conn = _db.get_connection(_db_path(args))
    total = len(tidal_ids)

    ok = errors = already = 0

    for i, tidal_id in enumerate(tidal_ids, 1):
        print(f"  [{i}/{total}] TIDAL ID {tidal_id}", end=" ")

        # Resolve Spotify and Deezer IDs from DB or MusicBrainz
        sp_id = dz_id = None
        db_entry = _db.get_artist_by_platform(conn, "TIDAL", tidal_id)

        if db_entry:
            artist_id_db = db_entry["id"]
            plats = {p["platform"]: p["platform_id"]
                     for p in _db.get_artist_platforms(conn, artist_id_db)}
            sp_id = plats.get("Spotify")
            dz_id = plats.get("Deezer")
            name  = db_entry["name"]
        else:
            # Not in DB — resolve now
            name = tidal.get_artist_name(tidal_id)
            if name:
                artist_info, plat_list = musicbrainz.lookup_artist(name, tidal_id=tidal_id)
                if artist_info:
                    _db.upsert_artist(conn, artist_info.get("name", name),
                                      artist_info.get("id", ""), plat_list)
                    plats = {p["platform"]: p["id"] for p in plat_list}
                    sp_id = plats.get("Spotify")
                    dz_id = plats.get("Deezer")

        print(f"({name or '?'}) ", end="")

        results = []
        for platform in platforms:
            try:
                if platform == "tidal":
                    _follow.tidal_follow(tidal_id)
                    results.append("TIDAL✓")
                elif platform == "spotify" and sp_id:
                    _follow.spotify_follow([sp_id])
                    results.append("Spotify✓")
                elif platform == "spotify" and not sp_id:
                    results.append("Spotify(sin ID)")
                elif platform == "deezer" and dz_id:
                    _follow.deezer_follow(dz_id)
                    results.append("Deezer✓")
                elif platform == "deezer" and not dz_id:
                    results.append("Deezer(sin ID)")
            except Exception as e:
                results.append(f"{platform}✗({e})")
                errors += 1

        print(" | ".join(results))
        ok += 1

        if i < total:
            time.sleep(0.5)  # be polite

    conn.close()
    print(f"\n  Completado: {ok} procesados, {errors} errores de {total} total.")


def _db_path(args) -> Path:
    if hasattr(args, "db") and args.db:
        return Path(args.db)
    return _db.DEFAULT_DB


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        prog="odesli",
        description="Cross-platform music ID lookup + local database",
    )
    parser.add_argument("--version", action="version", version=f"odesli {__version__}")
    parser.add_argument("--db", metavar="PATH", help=f"Ruta a la DB (default: {_db.DEFAULT_DB})")

    sub = parser.add_subparsers(dest="command")

    # ── artist ──
    p_artist = sub.add_parser("artist", help="Buscar artista en todas las plataformas")
    p_artist.add_argument("name",           nargs="?",           help="Nombre del artista")
    p_artist.add_argument("--tidal-id",    "-t", metavar="ID",  help="TIDAL artist ID")
    p_artist.add_argument("--spotify-id",  metavar="ID",        help="Spotify artist ID")
    p_artist.add_argument("--deezer-id",   metavar="ID",        help="Deezer artist ID")
    p_artist.add_argument("--youtube-id",  metavar="ID",        help="YouTube channel ID")
    p_artist.add_argument("--url",         metavar="URL",       help="URL de cualquier plataforma")
    p_artist.add_argument("--from-file",  "-f", metavar="TXT",  help="Archivo .txt con un TIDAL ID por línea")
    p_artist.add_argument("--from-csv",   "-c", metavar="CSV",  help="CSV con columnas: Artist ID, _, Artist Name, URL (sin llamar a TIDAL API)")
    p_artist.add_argument("--ids-only",   action="store_true")
    p_artist.add_argument("--no-save",    action="store_true", help="No guardar en DB")
    p_artist.add_argument("--reset",      action="store_true", help="Ignorar checkpoint y empezar desde el principio")
    p_artist.add_argument("--json",       "-j", action="store_true")

    # ── track ──
    p_track = sub.add_parser("track", help="Buscar track/álbum (via Songlink)")
    p_track.add_argument("url",         nargs="?",          help="URL del track/álbum")
    p_track.add_argument("--platform",  "-p",               help="tidal, spotify, deezer...")
    p_track.add_argument("--type",      "-t", dest="type_", default="song")
    p_track.add_argument("--id",        "-i",               help="ID en la plataforma")
    p_track.add_argument("--country",   "-c", default="US")
    p_track.add_argument("--key",       "-k",               help="API key Songlink")
    p_track.add_argument("--ids-only",  action="store_true")
    p_track.add_argument("--no-save",   action="store_true", help="No guardar en DB")
    p_track.add_argument("--json",      "-j", action="store_true")

    # ── db ──
    p_db = sub.add_parser("db", help="Consultar la base de datos local")
    p_db.add_argument("--search",    "-s", metavar="NOMBRE", help="Buscar artistas por nombre")
    p_db.add_argument("--artist-id", "-a", type=int,          help="Ver plataformas de un artista (por DB id)")
    p_db.add_argument("--stats",     action="store_true",     help="Estadísticas de la DB")

    # ── login ──
    p_login = sub.add_parser("login", help="Autenticar con Spotify o Deezer")
    p_login.add_argument("platform", choices=["spotify", "deezer", "status"])
    p_login.add_argument("--client-id",     metavar="ID")
    p_login.add_argument("--client-secret", metavar="SECRET")
    p_login.add_argument("--app-id",        metavar="ID")
    p_login.add_argument("--secret",        metavar="SECRET")

    # ── follow ──
    p_follow = sub.add_parser("follow", help="Seguir artistas en TIDAL, Spotify y Deezer")
    p_follow.add_argument("--tidal-id",  "-t", metavar="ID",  help="TIDAL artist ID único")
    p_follow.add_argument("--from-file", "-f", metavar="TXT", help="Archivo .txt con TIDAL IDs")
    p_follow.add_argument("--platforms", "-p", nargs="+",
                          choices=["tidal", "spotify", "deezer"],
                          help="Plataformas (default: todas)")

    args = parser.parse_args()

    if args.command == "artist":
        if not any([args.name, args.tidal_id, args.from_file, args.from_csv,
                    args.spotify_id, args.deezer_id, args.youtube_id, args.url]):
            p_artist.print_help(); sys.exit(1)
        cmd_artist(args)
    elif args.command == "track":
        if not args.url and not (args.platform and args.id):
            p_track.print_help(); sys.exit(1)
        cmd_track(args)
    elif args.command == "db":
        cmd_db(args)
    elif args.command == "login":
        cmd_login(args)
    elif args.command == "follow":
        cmd_follow(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
