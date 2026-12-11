"""Daftar grup yang memakai bot (untuk /broadcast). Disimpan di data/chats.json."""
import json
import logging
import os
import threading

from . import config

log = logging.getLogger(__name__)
_PATH = os.path.join(config.DATA_DIR, "chats.json")
_lock = threading.Lock()
_chats: set[int] = set()


def load() -> None:
    global _chats
    try:
        with open(_PATH) as f:
            _chats = {int(x) for x in json.load(f)}
    except FileNotFoundError:
        _chats = set()
    except Exception:
        log.exception("Gagal membaca chats.json")
        _chats = set()


def _save() -> None:
    tmp = _PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(sorted(_chats), f)
    os.replace(tmp, _PATH)


def add(chat_id: int) -> None:
    if chat_id in _chats:
        return
    with _lock:
        _chats.add(chat_id)
        _save()


def remove(chat_id: int) -> None:
    with _lock:
        _chats.discard(chat_id)
        _save()


def all_chats() -> list[int]:
    return sorted(_chats)
