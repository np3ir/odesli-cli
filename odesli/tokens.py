"""Token storage — ~/.odesli/tokens.json"""
import json
import time
from pathlib import Path

TOKENS_FILE = Path.home() / ".odesli" / "tokens.json"


def load() -> dict:
    if TOKENS_FILE.exists():
        try:
            return json.loads(TOKENS_FILE.read_text())
        except Exception:
            pass
    return {}


def save(data: dict):
    TOKENS_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKENS_FILE.write_text(json.dumps(data, indent=2))


def get(platform: str) -> dict | None:
    return load().get(platform)


def set_(platform: str, token_data: dict):
    data = load()
    data[platform] = token_data
    save(data)


def is_expired(token_data: dict, margin_sec: int = 60) -> bool:
    exp = token_data.get("expires_at", 0)
    return exp and time.time() > exp - margin_sec
