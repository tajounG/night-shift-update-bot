"""Posts to a Discord channel when a Roblox game is updated.

Each run checks the game once, posts if there is something new, and exits.
Python 3.10+, standard library only.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config.json"
NOTES_FILE = ROOT / "update-notes.txt"
STATE_FILE = ROOT / "state.json"

UNIVERSE_URL = "https://apis.roblox.com/universes/v1/places/{place_id}/universe"
GAME_URL = "https://games.roblox.com/v1/games?universeIds={universe_id}"
WEBHOOK_PREFIXES = (
    "https://discord.com/api/webhooks/",
    "https://discordapp.com/api/webhooks/",
)
USER_AGENT = "NightShiftUpdateBot/1.0"
MAX_NOTES_LENGTH = 3500  # Discord allows 4096 characters in an embed description
MAX_ATTEMPTS = 4


class BotError(Exception):
    """A problem worth showing to the owner in plain words."""


# ---------- pure logic ----------

def parse_time(text: str) -> datetime:
    """Parse a Roblox UTC timestamp, whatever its number of decimals."""
    base, _, fraction = text.rstrip("Z").partition(".")
    micros = int((fraction + "000000")[:6]) if fraction else 0
    parsed = datetime.strptime(base, "%Y-%m-%dT%H:%M:%S")
    return parsed.replace(microsecond=micros, tzinfo=timezone.utc)


def clean_notes(raw: str) -> str:
    """Drop comment lines, which start with //, and trim to Discord's limit."""
    lines = [line for line in raw.splitlines() if not line.startswith("//")]
    text = "\n".join(lines).strip()
    if len(text) > MAX_NOTES_LENGTH:
        text = text[: MAX_NOTES_LENGTH - 3].rstrip() + "..."
    return text


def notes_id(notes: str) -> str:
    return hashlib.sha256(notes.encode("utf-8")).hexdigest() if notes else ""


def decide(state: dict | None, updated: str, now: datetime, settle_minutes: int) -> str:
    """Return "baseline", "nothing", "wait" or "announce"."""
    if state is None:
        return "baseline"
    current = parse_time(updated)
    if current <= parse_time(state["updated"]):
        return "nothing"
    if now - current < timedelta(minutes=settle_minutes):
        return "wait"
    return "announce"


def build_message(game: dict, notes: str, config: dict) -> dict:
    role_id = config.get("ping_role_id")
    embed = {
        "title": f"🔦 {game['name']} just updated!"[:256],
        "url": f"https://www.roblox.com/games/{game['rootPlaceId']}",
        "description": notes or config["default_text"],
        "color": int(config["color"].lstrip("#"), 16),
        "timestamp": parse_time(game["updated"]).isoformat(),
        "footer": {"text": "Update went live"},
    }
    message = {
        "username": config["bot_name"],
        "embeds": [embed],
        "allowed_mentions": {"parse": [], "roles": [role_id] if role_id else []},
    }
    if config.get("bot_avatar_url"):
        message["avatar_url"] = config["bot_avatar_url"]
    if role_id:
        message["content"] = f"<@&{role_id}>"
    return message


def clean_tiktok_url(text: str) -> str:
    """Accept only TikTok video links, and drop the tracking part."""
    parts = urllib.parse.urlsplit(text.strip())
    host = (parts.hostname or "").lower()
    path = parts.path.rstrip("/")
    segments = path.strip("/").split("/")
    short_link = host in ("vm.tiktok.com", "vt.tiktok.com") or segments[0] == "t"
    is_video = len(segments) == 3 and segments[1] in ("video", "photo")
    if (
        parts.scheme != "https"
        or not (host == "tiktok.com" or host.endswith(".tiktok.com"))
        or not path
        or any(char.isspace() or char in "<>" for char in path)
        or not (short_link or is_video)
    ):
        raise BotError("That is not a TikTok video link. In TikTok, tap Share, then Copy link.")
    return f"https://{host}{path}"


def build_tiktok_message(video_url: str, config: dict) -> dict:
    message = {
        "username": config["bot_name"],
        "content": f"🎬 **New TikTok just dropped!**\n{video_url}",
        "allowed_mentions": {"parse": []},
    }
    profile = config.get("tiktok_profile")
    if profile:
        message["content"] += f"\nMore videos: <{profile}>"
    if config.get("bot_avatar_url"):
        message["avatar_url"] = config["bot_avatar_url"]
    return message


def check_config(config: dict) -> None:
    place_id = config.get("place_id")
    if place_id is None:
        raise BotError(
            "place_id is not set. Open your game's page on Roblox, copy the number "
            "after /games/ in the address, and put it in config.json."
        )
    if isinstance(place_id, bool) or not isinstance(place_id, int) or place_id <= 0:
        raise BotError("place_id must be a plain number, with no quotes.")
    role_id = config.get("ping_role_id")
    if role_id is not None and not (isinstance(role_id, str) and role_id.isdigit()):
        raise BotError('ping_role_id must be digits inside quotes, like "123", or null.')


# ---------- network and files ----------

def request_json(url: str, body: dict | None = None):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    # The webhook address is a secret, so errors name only the host.
    host = url.split("/")[2]
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            request = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            # After a 5xx on a post, Discord may already have shown the message,
            # so only reads are retried then.
            retry = error.code == 429 or (error.code >= 500 and body is None)
            if not retry or attempt == MAX_ATTEMPTS:
                raise BotError(f"{host} answered with error {error.code}.") from None
            try:
                delay = float(error.headers.get("Retry-After", ""))
            except ValueError:
                delay = 2.0 ** attempt
            time.sleep(min(max(delay, 1.0), 60.0))
        except (urllib.error.URLError, TimeoutError):
            if body is not None or attempt == MAX_ATTEMPTS:
                raise BotError(f"Could not reach {host}.") from None
            time.sleep(2 ** attempt)


def fetch_game(place_id: int) -> dict:
    found = request_json(UNIVERSE_URL.format(place_id=place_id))
    universe_id = (found or {}).get("universeId")
    if not universe_id:
        raise BotError(f"Roblox has no game with place_id {place_id}.")
    games = (request_json(GAME_URL.format(universe_id=universe_id)) or {}).get("data") or []
    if not games:
        raise BotError("Roblox returned no details for this game. Is it public?")
    game = games[0]
    missing = [key for key in ("name", "rootPlaceId", "updated") if not game.get(key)]
    if missing:
        raise BotError(f"Roblox's answer is missing: {', '.join(missing)}.")
    return game


def load_state(place_id: int) -> dict | None:
    if not STATE_FILE.exists():
        return None
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    # A different place_id means a different game, so start again.
    return state if state.get("place_id") == place_id else None


def save_state(place_id: int, updated: str, last_notes: str) -> None:
    state = {"place_id": place_id, "updated": updated, "last_notes": last_notes}
    temporary = STATE_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    temporary.replace(STATE_FILE)


def get_webhook(name: str = "DISCORD_WEBHOOK_URL") -> str:
    webhook = os.environ.get(name, "").strip()
    if not webhook.startswith(WEBHOOK_PREFIXES):
        raise BotError(f"The {name} secret is missing or is not a Discord webhook.")
    return webhook


def run(test: bool) -> str:
    config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    check_config(config)
    webhook = get_webhook()
    place_id = config["place_id"]
    game = fetch_game(place_id)
    raw_notes = NOTES_FILE.read_text(encoding="utf-8") if NOTES_FILE.exists() else ""
    notes = clean_notes(raw_notes)

    if test:
        message = build_message(game, notes, {**config, "ping_role_id": None})
        message["content"] = "Test post, not a real update."
        request_json(webhook, message)
        return "Test message sent."

    state = load_state(place_id)
    action = decide(state, game["updated"], datetime.now(timezone.utc), config["settle_minutes"])
    if action == "baseline":
        save_state(place_id, game["updated"], "")
        return f"Now watching {game['name']}. The next update will be posted."
    if action == "nothing":
        return "No new update."
    if action == "wait":
        return "New update found. Waiting in case more changes follow."

    # Notes that were already posted are not posted twice.
    fresh = notes if notes_id(notes) != state.get("last_notes") else ""
    request_json(webhook, build_message(game, fresh, config))
    save_state(place_id, game["updated"], notes_id(notes))
    return "Update posted."


def announce_tiktok(link: str) -> str:
    config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    webhook = get_webhook("ANNOUNCE_WEBHOOK_URL")
    request_json(webhook, build_tiktok_message(clean_tiktok_url(link), config))
    return "TikTok announced."


def main() -> int:
    try:
        if "--tiktok" in sys.argv[1:]:
            print(announce_tiktok(os.environ.get("TIKTOK_URL", "")))
        else:
            print(run(test="--test" in sys.argv[1:]))
        return 0
    except BotError as error:
        print(f"Problem: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
