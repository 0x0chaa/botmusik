import os


def _int(name: str, default: int) -> int:
    value = os.environ.get(name, "").strip()
    return int(value) if value else default


API_ID = _int("API_ID", 0)
API_HASH = os.environ.get("API_HASH", "").strip()
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
SESSION_STRING = os.environ.get("SESSION_STRING", "").strip()

OWNER_ID = _int("OWNER_ID", 0)
OWNER_USERNAME = os.environ.get("OWNER_USERNAME", "").strip()
UPDATES_URL = os.environ.get("UPDATES_URL", "").strip()  # link channel update (opsional)
SUPPORT_URL = os.environ.get("SUPPORT_URL", "").strip()  # link grup support (opsional)
MAX_DURATION = _int("MAX_DURATION_MIN", 120) * 60  # batas audio (2 jam), 0 = tanpa batas
CACHE_HOURS = _int("CACHE_HOURS", 6)
COLOR_BUTTONS = _int("COLOR_BUTTONS", 1)  # 1 = tombol kontrol berwarna (via Bot API)
DELETE_COMMANDS = _int("DELETE_COMMANDS", 1)  # 1 = hapus pesan perintah di grup setelah bot membalas
MAX_PLAYLIST = _int("MAX_PLAYLIST", 25)  # maksimal lagu yang diambil dari 1 playlist/album

# Video (/vplay)
VIDEO_QUALITY = _int("VIDEO_QUALITY", 480)  # 360 / 480 / 720 / 1080
VIDEO_STREAM = _int("VIDEO_STREAM", 1)  # 1 = video di-stream langsung (cepat), 0 = unduh dulu
MAX_VIDEO_CHATS = _int("MAX_VIDEO_CHATS", 4)  # grup yang boleh streaming video bersamaan
MAX_VIDEO_DURATION = _int("MAX_VIDEO_DURATION_MIN", 300) * 60  # batas video (5 jam), 0 = tanpa batas

DATA_DIR = os.environ.get("DATA_DIR", "/app/data")
DOWNLOAD_DIR = os.path.join(DATA_DIR, "downloads")
COOKIES_FILE = os.path.join(DATA_DIR, "cookies.txt")


def check() -> None:
    missing = [n for n, v in (("API_ID", API_ID), ("API_HASH", API_HASH), ("BOT_TOKEN", BOT_TOKEN)) if not v]
    if missing:
        raise SystemExit(f"Isi dulu di file .env: {', '.join(missing)}")
