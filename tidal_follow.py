#!/usr/bin/env python3
"""
tidal_follow.py — Sigue artistas en TIDAL desde un archivo TSV.

Formato del archivo (tab-separado, primera columna = Artist ID):
    Artist ID    Column1    Artist Name    TIDDL
    10047789     1          11:11          https://tidal.com/artist/10047789

Uso:
    py tidal_follow.py artistas.tsv
    py tidal_follow.py artistas.tsv --dry-run
"""
import sys
import json
import time
import urllib.request
import urllib.parse
import urllib.error
from pathlib import Path

CHECKPOINT_DIR = Path.home() / ".odesli"
AUTH_FILE      = Path.home() / ".tiddl" / "auth.json"


def get_token() -> tuple[str, str] | tuple[None, None]:
    try:
        data = json.loads(AUTH_FILE.read_text())
        return data.get("token"), str(data.get("user_id", ""))
    except Exception:
        return None, None


def tidal_follow(artist_id: str, token: str, user_id: str) -> tuple[bool, str]:
    """Follow artist. Returns (success, status_msg)."""
    url  = f"https://api.tidal.com/v1/users/{user_id}/favorites/artists?countryCode=US"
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
            return True, "OK"
    except urllib.error.HTTPError as e:
        if e.code == 409:
            return True, "ya seguido"
        if e.code == 401:
            return False, "token expirado"
        if e.code == 404:
            return False, "artista no encontrado"
        body = ""
        try:
            body = e.read().decode("utf-8", errors="ignore")
        except Exception:
            pass
        if "limit" in body.lower() or "maximum" in body.lower():
            return False, "LIMITE_ALCANZADO"
        return False, f"HTTP {e.code}: {body[:200]}"
    except Exception as e:
        return False, str(e)


def load_file(path: Path) -> list[tuple[str, str]]:
    """
    Parses CSV or TSV. Auto-detects delimiter.
    Expects: Artist ID, Column1, Artist Name, URL
    Returns list of (artist_id, artist_name).
    """
    import csv
    content = path.read_text(encoding="utf-8-sig")  # handles BOM
    # Auto-detect delimiter
    sample = content[:1024]
    delim  = "\t" if sample.count("\t") > sample.count(",") else ","
    rows   = []
    reader = csv.reader(content.splitlines(), delimiter=delim)
    for i, parts in enumerate(reader):
        if not parts:
            continue
        artist_id = parts[0].strip()
        if not artist_id.isdigit():
            continue  # skip header or empty
        artist_name = parts[2].strip() if len(parts) > 2 else "?"
        rows.append((artist_id, artist_name))
    return rows


def checkpoint_path(file_path: Path) -> Path:
    return CHECKPOINT_DIR / f"follow_{file_path.stem}.txt"


def load_checkpoint(file_path: Path) -> int:
    cp = checkpoint_path(file_path)
    try:
        return int(cp.read_text().strip()) if cp.exists() else 0
    except Exception:
        return 0


def save_checkpoint(file_path: Path, line: int):
    cp = checkpoint_path(file_path)
    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_text(str(line))


def clear_checkpoint(file_path: Path):
    cp = checkpoint_path(file_path)
    if cp.exists():
        cp.unlink()


def main():
    dry_run = "--dry-run" in sys.argv
    args    = [a for a in sys.argv[1:] if not a.startswith("--")]

    if not args:
        print(__doc__)
        sys.exit(1)

    path = Path(args[0])
    if not path.exists():
        print(f"  Archivo no encontrado: {path}")
        sys.exit(1)

    token, user_id = get_token()
    if not dry_run and (not token or not user_id):
        print("  No hay token de TIDAL. Corre: tiddl auth login --tv")
        sys.exit(1)

    rows      = load_file(path)
    total     = len(rows)
    resume_at = load_checkpoint(path)

    if resume_at > 0:
        print(f"\n  Reanudando desde {resume_at + 1} de {total}...")
    else:
        print(f"\n  Siguiendo {total} artistas en TIDAL{' (DRY RUN)' if dry_run else ''}...\n")

    ok = skipped = errors = 0

    try:
        for i, (artist_id, name) in enumerate(rows, 1):
            if i <= resume_at:
                continue

            if dry_run:
                print(f"  [{i}/{total}] {name} ({artist_id}) — DRY RUN")
                ok += 1
                continue

            success, msg = tidal_follow(artist_id, token, user_id)

            if msg == "ya seguido":
                print(f"  [{i}/{total}] {name} ({artist_id}) — ya seguido")
                skipped += 1
            elif success:
                print(f"  [{i}/{total}] {name} ({artist_id}) — OK")
                ok += 1
            elif msg == "LIMITE_ALCANZADO":
                print(f"\n  TIDAL: limite de 10,000 artistas alcanzado en [{i}/{total}].")
                print(f"  Seguidos en esta sesion: {ok} | Total procesados: {i}")
                save_checkpoint(path, i - 1)
                sys.exit(0)
            else:
                print(f"  [{i}/{total}] {name} ({artist_id}) — ERROR: {msg}")
                if msg == "token expirado":
                    print("  Token expirado. Corre: tiddl auth logout && tiddl auth login --tv")
                    save_checkpoint(path, i - 1)
                    sys.exit(1)
                errors += 1

            save_checkpoint(path, i)
            time.sleep(0.3)  # 300ms entre requests

    except KeyboardInterrupt:
        print(f"\n  Interrumpido. Checkpoint guardado — corre de nuevo para reanudar.")
        sys.exit(0)

    clear_checkpoint(path)
    print(f"\n  Completado: {ok} seguidos, {skipped} ya existian, {errors} errores de {total} total.")


if __name__ == "__main__":
    main()
