"""Emoji premium (custom emoji). Diatur owner lewat /setemoji, disimpan di data/emoji.json.

Butuh pemilik bot (di @BotFather) berlangganan Telegram Premium.
Kalau belum diatur / gagal, emoji biasa yang dipakai.
"""
import json
import logging
import os

from . import config

log = logging.getLogger(__name__)
_PATH = os.path.join(config.DATA_DIR, "emoji.json")

# nama -> emoji biasa yang dipakai di pesan bot
DEFAULTS = {
    "play": "▶️",
    "video": "🎬",
    "antrean": "➕",
    "cari": "🔎",
    "close": "❎️",
    "stop": "⏹",
    "skip": "⏭",
    "jeda": "⏸",
    "selesai": "✅",
    "gagal": "❌",
    "musik": "🎵",
    "ping": "🏓",
    "koneksi": "⚡",
    "voice": "🔊",
    "spotify": "🎧",
    "playlist": "📃",
    "durasi": "⏱",
    "refresh": "🔄",
}

_ids: dict[str, str] = {}


def load() -> None:
    global _ids
    try:
        with open(_PATH) as f:
            _ids = {k: str(v) for k, v in json.load(f).items() if k in DEFAULTS}
    except FileNotFoundError:
        _ids = {}
    except Exception:
        log.exception("Gagal membaca emoji.json")
        _ids = {}


def _save() -> None:
    tmp = _PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(_ids, f)
    os.replace(tmp, _PATH)


def set_id(name: str, emoji_id: str | None) -> None:
    if emoji_id:
        _ids[name] = emoji_id
    else:
        _ids.pop(name, None)
    _save()


def current() -> dict[str, str]:
    return dict(_ids)


def tag(name: str) -> str:
    base = DEFAULTS[name]
    eid = _ids.get(name)
    return f'<emoji id="{eid}">{base}</emoji>' if eid else base


def apply(text: str) -> str:
    """Ganti emoji biasa di teks dengan emoji premium yang sudah diatur."""
    if not text or not _ids or "<emoji id=" in text:
        return text
    for name, eid in _ids.items():
        base = DEFAULTS[name]
        if base in text:
            text = text.replace(base, f'<emoji id="{eid}">{base}</emoji>')
    return text
