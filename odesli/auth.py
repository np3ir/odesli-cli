"""OAuth 2.0 flow para Spotify y Deezer — servidor local para capturar callback."""
import json
import time
import base64
import urllib.request
import urllib.parse
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from threading import Thread

from . import tokens as _tokens

REDIRECT_PORT = 8765
REDIRECT_URI  = f"http://localhost:{REDIRECT_PORT}/callback"

# ── Spotify ───────────────────────────────────────────────────────────────────

SPOTIFY_AUTH_URL  = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_SCOPE     = "user-follow-modify user-follow-read"


def spotify_login(client_id: str, client_secret: str) -> dict:
    """Full OAuth flow. Opens browser, captures code, exchanges for token."""
    code = _oauth_capture_code(
        auth_url    = SPOTIFY_AUTH_URL,
        params      = {
            "client_id":     client_id,
            "response_type": "code",
            "redirect_uri":  REDIRECT_URI,
            "scope":         SPOTIFY_SCOPE,
        }
    )
    # Exchange code for token
    credentials = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    req = urllib.request.Request(
        SPOTIFY_TOKEN_URL,
        data    = urllib.parse.urlencode({
            "grant_type":   "authorization_code",
            "code":         code,
            "redirect_uri": REDIRECT_URI,
        }).encode(),
        headers = {
            "Authorization": f"Basic {credentials}",
            "Content-Type":  "application/x-www-form-urlencoded",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read())

    token_data = {
        "access_token":  data["access_token"],
        "refresh_token": data.get("refresh_token"),
        "expires_at":    int(time.time()) + data.get("expires_in", 3600),
        "client_id":     client_id,
        "client_secret": client_secret,
    }
    _tokens.set_("spotify", token_data)
    return token_data


def spotify_refresh(token_data: dict) -> dict:
    credentials = base64.b64encode(
        f"{token_data['client_id']}:{token_data['client_secret']}".encode()
    ).decode()
    req = urllib.request.Request(
        SPOTIFY_TOKEN_URL,
        data    = urllib.parse.urlencode({
            "grant_type":    "refresh_token",
            "refresh_token": token_data["refresh_token"],
        }).encode(),
        headers = {
            "Authorization": f"Basic {credentials}",
            "Content-Type":  "application/x-www-form-urlencoded",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read())

    token_data["access_token"] = data["access_token"]
    token_data["expires_at"]   = int(time.time()) + data.get("expires_in", 3600)
    if "refresh_token" in data:
        token_data["refresh_token"] = data["refresh_token"]
    _tokens.set_("spotify", token_data)
    return token_data


def get_spotify_token() -> str | None:
    """Returns valid access token, refreshing if needed."""
    td = _tokens.get("spotify")
    if not td:
        return None
    if _tokens.is_expired(td):
        td = spotify_refresh(td)
    return td.get("access_token")


# ── Deezer ────────────────────────────────────────────────────────────────────

DEEZER_AUTH_URL  = "https://connect.deezer.com/oauth/auth.php"
DEEZER_TOKEN_URL = "https://connect.deezer.com/oauth/access_token.php"
DEEZER_PERMS     = "manage_library,offline_access"


def deezer_login(app_id: str, secret: str) -> dict:
    code = _oauth_capture_code(
        auth_url = DEEZER_AUTH_URL,
        params   = {
            "app_id":       app_id,
            "redirect_uri": REDIRECT_URI,
            "perms":        DEEZER_PERMS,
        }
    )
    url = (
        f"{DEEZER_TOKEN_URL}"
        f"?app_id={app_id}&secret={secret}&code={code}&output=json"
    )
    with urllib.request.urlopen(url, timeout=15) as r:
        data = json.loads(r.read())

    token_data = {
        "access_token": data["access_token"],
        "expires":      data.get("expires", 0),
        "app_id":       app_id,
        "secret":       secret,
    }
    _tokens.set_("deezer", token_data)
    return token_data


def get_deezer_token() -> str | None:
    td = _tokens.get("deezer")
    return td.get("access_token") if td else None


# ── Local OAuth callback server ───────────────────────────────────────────────

_captured_code: dict = {}


class _CallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        _captured_code["code"]  = params.get("code", [""])[0]
        _captured_code["error"] = params.get("error", [""])[0]
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"<html><body><h2>Autenticado. Puedes cerrar esta ventana.</h2></body></html>")

    def log_message(self, *args):
        pass  # silence server logs


def _oauth_capture_code(auth_url: str, params: dict) -> str:
    _captured_code.clear()
    full_url = f"{auth_url}?{urllib.parse.urlencode(params)}"

    server = HTTPServer(("localhost", REDIRECT_PORT), _CallbackHandler)
    thread = Thread(target=server.handle_request, daemon=True)
    thread.start()

    print(f"  Abriendo navegador para autenticación...")
    webbrowser.open(full_url)

    thread.join(timeout=120)
    server.server_close()

    if _captured_code.get("error"):
        raise RuntimeError(f"OAuth error: {_captured_code['error']}")
    if not _captured_code.get("code"):
        raise RuntimeError("No se recibió código de autorización (timeout).")

    return _captured_code["code"]
