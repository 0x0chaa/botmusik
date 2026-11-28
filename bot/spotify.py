"""Baca daftar lagu dari link Spotify (track / album / playlist) tanpa API key.

Spotify tidak bisa diunduh langsung (DRM), jadi kita ambil judul + artis
dari halaman embed publik Spotify, lalu lagunya dicari di YouTube.
"""
import json
import logging
import re
import urllib.request

log = logging.getLogger(__name__)

SPOTIFY_RE = re.compile(
    r"open\.spotify\.com/(?:intl-[a-z]+/)?(?:embed/)?(track|album|playlist)/([A-Za-z0-9]+)", re.I
)
_NEXT_DATA_RE = re.compile(
    r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S
)
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


class SpotifyError(Exception):
    pass


def is_spotify(text: str) -> bool:
    return bool(SPOTIFY_RE.search(text or ""))


def _find(obj, key):
    """Cari dict pertama (rekursif) yang punya `key`."""
    if isinstance(obj, dict):
        if key in obj:
            return obj
        for v in obj.values():
            found = _find(v, key)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find(v, key)
            if found is not None:
                return found
    return None


def _artists(entity: dict) -> str:
    artists = entity.get("artists") or []
    names = [a.get("name") for a in artists if isinstance(a, dict) and a.get("name")]
    return ", ".join(names) or entity.get("subtitle") or ""


def resolve(url: str, limit: int = 25) -> tuple[str, list[dict]]:
    """Return (nama koleksi, [{"query", "title", "duration"}]). Blocking: panggil lewat to_thread."""
    m = SPOTIFY_RE.search(url)
    if not m:
        raise SpotifyError("Link Spotify tidak dikenali. Pakai link open.spotify.com.")
    kind, sid = m.group(1).lower(), m.group(2)
    embed = f"https://open.spotify.com/embed/{kind}/{sid}"
    req = urllib.request.Request(embed, headers={"User-Agent": _UA, "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            html = resp.read().decode("utf-8", "replace")
    except Exception as e:
        log.warning("Spotify embed gagal: %s", e)
        raise SpotifyError("Gagal membaca link Spotify. Coba lagi nanti.") from e

    match = _NEXT_DATA_RE.search(html)
    if not match:
        raise SpotifyError("Gagal membaca data Spotify (mungkin playlist private).")
    data = json.loads(match.group(1))
    entity = _find(data, "trackList") or _find(data, "artists")
    if not entity:
        raise SpotifyError("Lagu di link Spotify ini tidak ditemukan.")

    name = entity.get("name") or entity.get("title") or "Spotify"
    items: list[dict] = []
    if kind == "track" or "trackList" not in entity:
        title = entity.get("name") or entity.get("title") or ""
        artist = _artists(entity)
        dur = int((entity.get("duration") or 0) / 1000)
        items.append({"query": f"{artist} - {title}".strip(" -"), "title": title, "duration": dur})
    else:
        for t in entity.get("trackList") or []:
            title = t.get("title") or t.get("name") or ""
            if not title:
                continue
            artist = t.get("subtitle") or _artists(t)
            dur = int((t.get("duration") or 0) / 1000)
            items.append({
                "query": f"{artist} - {title}".strip(" -"),
                "title": f"{title} — {artist}" if artist else title,
                "duration": dur,
            })
            if len(items) >= limit:
                break
    if not items:
        raise SpotifyError("Playlist kosong atau tidak bisa dibaca.")
    return name, items
