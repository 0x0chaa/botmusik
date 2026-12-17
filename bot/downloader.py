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
    video: bool = False
    query: str = ""  # diisi kalau lagu baru diunduh saat gilirannya (playlist)
    stream_audio: str = ""  # URL audio terpisah saat video di-stream langsung
    headers: dict | None = None  # header HTTP untuk stream langsung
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
        return DownloadError("YouTube memblokir server, pasang cookies.txt (lihat README)")
    if "Private video" in text or "unavailable" in text.lower():
        return DownloadError("Video tidak tersedia / private")
    return DownloadError("Gagal mengambil lagu, coba judul atau link lain")


def _extract(query: str) -> dict:
    """Ambil info lagu saja (tanpa format), supaya cepat & tidak memakai link stream lama."""
    target = query if URL_RE.match(query) else f"ytsearch1:{query}"
    opts = {**_opts(), "extract_flat": "in_playlist"}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(target, download=False)
    except yt_dlp.utils.DownloadError as e:
        raise _friendly(e) from e
    if info and "entries" in info:
        entries = [e for e in info["entries"] if e]
        if not entries:
            raise DownloadError("Lagu tidak ditemukan")
        info = entries[0]
    if not info:
        raise DownloadError("Lagu tidak ditemukan")
    return info


def _key(info: dict) -> str:
    extractor = info.get("extractor") or (info.get("ie_key") or "x").lower()
    return f"{extractor}_{info['id']}"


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


# Kalau YouTube menolak (403), coba ulang memakai klien YouTube lain
_CLIENT_FALLBACKS = [None, ["tv"], ["web_safari"], ["mweb"], ["android_vr"]]


def _source_url(info: dict) -> str:
    url = info.get("webpage_url") or info.get("url") or ""
    if not URL_RE.match(url) and info.get("id") and _key(info).startswith("youtube"):
        url = f"https://www.youtube.com/watch?v={info['id']}"
    return url


def _video_format() -> str:
    q = config.VIDEO_QUALITY
    # utamakan H.264 (avc1): paling ringan & paling cocok untuk video chat Telegram
    return (
        f"bestvideo[height<={q}][vcodec^=avc1]+bestaudio[ext=m4a]/"
        f"bestvideo[height<={q}][vcodec^=avc1]+bestaudio/"
        f"best[height<={q}][vcodec^=avc1]/"
        f"bestvideo[height<={q}]+bestaudio/"
        f"best[height<={q}]/best"
    )


def _download(info: dict, as_mp3: bool, video: bool = False) -> str:
    url = _source_url(info)
    last_err: Exception | None = None
    for clients in _CLIENT_FALLBACKS:
        opts = _opts()
        if video:
            opts["format"] = _video_format()
            opts["merge_output_format"] = "mp4"
            opts["outtmpl"] = os.path.join(
                config.DOWNLOAD_DIR, f"%(extractor)s_%(id)s_h{config.VIDEO_QUALITY}.%(ext)s"
            )
        else:
            opts["format"] = "bestaudio[ext=m4a]/bestaudio/best"
        if clients:
            opts["extractor_args"] = {"youtube": {"player_client": clients}}
        if as_mp3:
            opts["postprocessors"] = [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
            ]
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                result = ydl.extract_info(url, download=True)
                downloads = result.get("requested_downloads") or []
                path = downloads[0].get("filepath") if downloads else None
                if not path:
                    path = ydl.prepare_filename(result)
                    if as_mp3:
                        path = os.path.splitext(path)[0] + ".mp3"
            if os.path.isfile(path):
                return path
            last_err = DownloadError("File hasil unduhan tidak ditemukan")
        except yt_dlp.utils.DownloadError as e:
            last_err = e
            text = str(e)
            log.warning("Unduh gagal (client=%s): %s", clients or "default", text)
            if "403" not in text and "Forbidden" not in text and "format is not available" not in text:
                break  # error lain: tidak ada gunanya ganti client
    if isinstance(last_err, DownloadError):
        raise last_err
    raise _friendly(last_err or Exception("unknown"))


def _stream_urls(info: dict) -> tuple[str, str, dict]:
    """Ambil URL stream video (+ audio terpisah) tanpa mengunduh. Return (video, audio, headers)."""
    url = _source_url(info)
    last_err: Exception | None = None
    for clients in _CLIENT_FALLBACKS:
        opts = _opts()
        opts["format"] = _video_format()
        if clients:
            opts["extractor_args"] = {"youtube": {"player_client": clients}}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                r = ydl.extract_info(url, download=False)
            formats = r.get("requested_formats") or []
            if len(formats) >= 2:
                v, a = formats[0], formats[1]
                return v["url"], a["url"], v.get("http_headers") or {}
            if r.get("url"):
                return r["url"], "", r.get("http_headers") or {}
        except yt_dlp.utils.DownloadError as e:
            last_err = e
            log.warning("Ambil stream gagal (client=%s): %s", clients or "default", e)
    raise _friendly(last_err or Exception("stream tidak ditemukan"))


async def fetch(query: str, as_mp3: bool = False, video: bool = False, stream: bool | None = None) -> Track:
    info = await asyncio.to_thread(_extract, query)
    if info.get("is_live"):
        raise DownloadError("Siaran live tidak didukung")
    duration = int(info.get("duration") or 0)
    limit = config.MAX_VIDEO_DURATION if video else config.MAX_DURATION
    if limit and duration > limit:
        jenis = "video" if video else "lagu"
        raise DownloadError(f"Durasi {jenis} maksimal {limit // 60} menit")

    key = _key(info) + (f"_h{config.VIDEO_QUALITY}" if video else "")
    if stream is None:
        stream = video and bool(config.VIDEO_STREAM)

    cached = _cached(key, as_mp3)
    if video and stream and not cached:
        # video: langsung stream dari YouTube supaya cepat masuk video chat
        try:
            v_url, a_url, headers = await asyncio.to_thread(_stream_urls, info)
            return Track(
                title=info.get("title") or "Tanpa judul",
                duration=duration,
                path=v_url,
                url=_source_url(info),
                uploader=info.get("uploader") or info.get("channel") or "",
                video=True,
                stream_audio=a_url,
                headers=headers,
            )
        except DownloadError:
            log.warning("Stream langsung gagal, unduh dulu")

    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        path = _cached(key, as_mp3) or await asyncio.to_thread(_download, info, as_mp3, video)

    return Track(
        title=info.get("title") or "Tanpa judul",
        duration=duration,
        path=path,
        url=_source_url(info),
        uploader=info.get("uploader") or info.get("channel") or "",
        video=video,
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
