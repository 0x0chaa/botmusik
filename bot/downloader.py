"""Cari & unduh audio pakai yt-dlp (YouTube, SoundCloud, dll) dengan cache lokal."""
import asyncio
import glob
import logging
import os
import re
import time
from dataclasses import dataclass, field

import yt_dlp

from . import config

log = logging.getLogger(__name__)
URL_RE = re.compile(r"^https?://", re.I)
_locks: dict[str, asyncio.Lock] = {}


class DownloadError(Exception):
    pass


@dataclass
class Track:
    title: str
    duration: int
    path: str
    url: str = ""
    uploader: str = ""
    requested_by: str = ""
    requester_id: int = 0
    added: float = field(default_factory=time.time)


def fmt_duration(seconds: int) -> str:
    if not seconds:
        return "?"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _opts() -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "geo_bypass": True,
        "socket_timeout": 20,
        "retries": 3,
        "fragment_retries": 3,
        "outtmpl": os.path.join(config.DOWNLOAD_DIR, "%(extractor)s_%(id)s.%(ext)s"),
    }
    if os.path.isfile(config.COOKIES_FILE):
        opts["cookiefile"] = config.COOKIES_FILE
    return opts


def _friendly(err: Exception) -> DownloadError:
    text = str(err)
    log.warning("yt-dlp error: %s", text)
    if "Sign in to confirm" in text or "not a bot" in text:
        return DownloadError("YouTube memblokir server. Pasang cookies.txt (lihat README).")
    if "Private video" in text or "unavailable" in text.lower():
        return DownloadError("Video tidak tersedia / private.")
    return DownloadError("Gagal mengambil lagu. Coba judul atau link lain.")


def _extract(query: str) -> dict:
    target = query if URL_RE.match(query) else f"ytsearch1:{query}"
    try:
        with yt_dlp.YoutubeDL(_opts()) as ydl:
            info = ydl.extract_info(target, download=False)
    except yt_dlp.utils.DownloadError as e:
        raise _friendly(e) from e
    if info and "entries" in info:
        entries = [e for e in info["entries"] if e]
        if not entries:
            raise DownloadError("Lagu tidak ditemukan.")
        info = entries[0]
    if not info:
        raise DownloadError("Lagu tidak ditemukan.")
    return info


def _cached(key: str, as_mp3: bool) -> str | None:
    pattern = os.path.join(config.DOWNLOAD_DIR, glob.escape(key) + ".*")
    for path in glob.glob(pattern):
        if path.endswith((".part", ".ytdl", ".temp")):
            continue
        if as_mp3 and not path.endswith(".mp3"):
            continue
        os.utime(path)  # tandai baru dipakai supaya tidak dihapus cleanup
        return path
    return None


def _download(info: dict, as_mp3: bool) -> str:
    opts = _opts()
    opts["format"] = "bestaudio/best"
    if as_mp3:
        opts["postprocessors"] = [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
        ]
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            result = ydl.process_ie_result(info, download=True)
            downloads = result.get("requested_downloads") or []
            path = downloads[0].get("filepath") if downloads else None
            if not path:
                path = ydl.prepare_filename(result)
                if as_mp3:
                    path = os.path.splitext(path)[0] + ".mp3"
    except yt_dlp.utils.DownloadError as e:
        raise _friendly(e) from e
    if not os.path.isfile(path):
        raise DownloadError("File hasil unduhan tidak ditemukan.")
    return path


async def fetch(query: str, as_mp3: bool = False) -> Track:
    info = await asyncio.to_thread(_extract, query)
    if info.get("is_live"):
        raise DownloadError("Siaran live tidak didukung.")
    duration = int(info.get("duration") or 0)
    if config.MAX_DURATION and duration > config.MAX_DURATION:
        raise DownloadError(f"Durasi maksimal {config.MAX_DURATION // 60} menit.")

    key = f"{info.get('extractor', 'x')}_{info['id']}"
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        path = _cached(key, as_mp3) or await asyncio.to_thread(_download, info, as_mp3)

    return Track(
        title=info.get("title") or "Tanpa judul",
        duration=duration,
        path=path,
        url=info.get("webpage_url") or "",
        uploader=info.get("uploader") or info.get("channel") or "",
    )


async def cleanup_loop(in_use) -> None:
    """Hapus file cache yang lama & tidak sedang diputar, tiap 30 menit."""
    while True:
        await asyncio.sleep(1800)
        try:
            cutoff = time.time() - config.CACHE_HOURS * 3600
            busy = in_use()
            removed = 0
            for entry in os.scandir(config.DOWNLOAD_DIR):
                if entry.is_file() and entry.path not in busy and entry.stat().st_mtime < cutoff:
                    os.remove(entry.path)
                    removed += 1
            if removed:
                log.info("Cleanup: %d file dihapus", removed)
        except Exception:
            log.exception("Cleanup gagal")
