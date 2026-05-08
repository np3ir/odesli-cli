# odesli CLI — Comandos

Cross-platform music ID lookup usando MusicBrainz (artistas) y Songlink (tracks/álbumes).
Los resultados se guardan automáticamente en una base de datos SQLite local.

---

## Instalación

```
py -m pip install -e C:\!z\home\odesli-cli-main
```

Después de instalar, el comando `odesli` está disponible en cualquier terminal.

---

## odesli artist

Busca un artista en todas las plataformas usando MusicBrainz.

```
odesli artist "Bad Bunny"
odesli artist --tidal-id 8027279
odesli artist --from-file artistas.txt
```

### Opciones

| Opción | Corto | Descripción |
|---|---|---|
| `name` | | Nombre del artista (argumento posicional) |
| `--tidal-id ID` | `-t` | TIDAL artist ID — resuelve el nombre automáticamente y desambigua exacto en MusicBrainz |
| `--from-file TXT` | `-f` | Archivo .txt con un TIDAL ID por línea (bulk processing) |
| `--ids-only` | | Solo muestra IDs, sin URLs |
| `--no-save` | | No guarda en la DB |
| `--json` | `-j` | Output JSON raw |

### Formato del archivo .txt

```
# Líneas con # son comentarios e se ignoran
8027279
6217177
7553669
```

### Plataformas devueltas

MusicBrainz, Spotify, TIDAL, Deezer, Apple Music, iTunes, YouTube, YouTube Music,
SoundCloud, Discogs, Last.fm, Wikidata, AllMusic, Bandcamp, Twitter, Instagram, Facebook.

---

## odesli track

Busca un track o álbum en todas las plataformas usando la API de Songlink/Odesli.

```
odesli track https://open.spotify.com/track/4Km5HrUvYTaSUfiSGPJeQR
odesli track https://tidal.com/browse/album/12345
odesli track --platform spotify --id 4Km5HrUvYTaSUfiSGPJeQR
```

### Opciones

| Opción | Corto | Descripción |
|---|---|---|
| `url` | | URL del track/álbum de cualquier plataforma |
| `--platform PLAT` | `-p` | Plataforma: `spotify`, `tidal`, `deezer`, `appleMusic`... |
| `--type TYPE` | `-t` | `song` (default) o `album` |
| `--id ID` | `-i` | ID en la plataforma (requiere `--platform`) |
| `--country CC` | `-c` | Código de país ISO (default: `US`) |
| `--key KEY` | `-k` | API key de Songlink (60 req/min vs 10 sin key) |
| `--ids-only` | | Solo muestra IDs |
| `--no-save` | | No guarda en la DB |
| `--json` | `-j` | Output JSON raw |

---

## odesli db

Consulta la base de datos local.

```
odesli db --stats
odesli db --search "bad bunny"
odesli db --artist-id 1
```

### Opciones

| Opción | Corto | Descripción |
|---|---|---|
| `--stats` | | Total de artistas, tracks y platform links en la DB |
| `--search NOMBRE` | `-s` | Buscar artistas por nombre (parcial) |
| `--artist-id ID` | `-a` | Ver todos los IDs de plataforma de un artista (por DB id) |

---

## odesli login

Autentica con Spotify o Deezer. TIDAL usa el token de tiddl automáticamente.

```
odesli login status              # ver estado de autenticación
odesli login spotify             # abre navegador, OAuth Spotify
odesli login deezer              # abre navegador, OAuth Deezer
```

### Requisitos

**Spotify** — Crear app en https://developer.spotify.com/dashboard
- Redirect URI a configurar: `http://localhost:8765/callback`
- Necesitas: `Client ID` y `Client Secret`

**Deezer** — Crear app en https://developers.deezer.com/myapps
- Redirect URI a configurar: `http://localhost:8765/callback`
- Necesitas: `App ID` y `Secret Key`

**TIDAL** — Sin pasos adicionales. Usa el token de tiddl (`~/.tiddl/auth.json`).

---

## odesli follow

Sigue artistas en TIDAL, Spotify y Deezer simultáneamente.
Usa la DB local para resolver IDs. Si el artista no está en la DB, lo busca automáticamente.

```
odesli follow --tidal-id 8027279
odesli follow --from-file artistas.txt
odesli follow --from-file artistas.txt --platforms tidal spotify
```

### Opciones

| Opción | Corto | Descripción |
|---|---|---|
| `--tidal-id ID` | `-t` | TIDAL artist ID |
| `--from-file TXT` | `-f` | Archivo .txt con un TIDAL ID por línea |
| `--platforms` | `-p` | Plataformas a usar: `tidal`, `spotify`, `deezer` (default: todas) |

### Flujo interno

1. Lee TIDAL ID del archivo o argumento
2. Busca el artista en la DB local (IDs de Spotify y Deezer)
3. Si no está en DB → resuelve via TIDAL API + MusicBrainz y guarda
4. Hace follow en cada plataforma configurada
5. Muestra resultado por artista: `TIDAL✓ | Spotify✓ | Deezer✓`

---

## Opción global

| Opción | Descripción |
|---|---|
| `--db PATH` | Ruta personalizada para la DB (default: `~/.odesli/music.db`) |
| `--version` | Muestra la versión |

---

## Base de datos

Ubicación por defecto: `C:\Users\DJELVIGILANTE\.odesli\music.db`

Tablas:
- `artists` — nombre, MBID, fecha
- `artist_platforms` — platform, platform_id, url por artista
- `tracks` — título, artista, page_url
- `track_platforms` — platform, platform_id, url por track
