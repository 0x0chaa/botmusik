"""Antrean per grup + streaming ke voice chat lewat py-tgcalls."""
import asyncio
import logging
from collections import defaultdict

from pyrogram import Client
from pyrogram.errors import FloodWait
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from pytgcalls import PyTgCalls
from pytgcalls import filters as fl
from pytgcalls.types import AudioQuality, MediaStream

from . import config, emoji
from . import downloader
from .downloader import Track, fmt_duration

try:
    from pytgcalls.types import VideoQuality
except ImportError:  # versi lama
    VideoQuality = None

log = logging.getLogger(__name__)


class VoiceChatError(Exception):
    pass


class Player:
    def __init__(self, bot: Client, assistant: Client):
        self.bot = bot
        self.assistant = assistant
        self.calls = PyTgCalls(assistant)
        self.queues: dict[int, list[Track]] = defaultdict(list)
        self.paused: set[int] = set()
        self.locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.joined: set[int] = set()
        self.np_msgs: dict[int, list[int]] = defaultdict(list)
        self.call_mode: dict[int, str] = {}  # "audio" / "video" yang sedang dipakai di tiap grup  # pesan "Sekarang diputar" per grup
        self.calls.on_update(fl.stream_end())(self._on_stream_end)

    async def start(self) -> None:
        await self.calls.start()

    # ---------- util ----------
    async def _calls(self, new: str, old: str, *args):
        """Panggil method py-tgcalls (nama baru v2, fallback nama lama)."""
        fn = getattr(self.calls, new, None) or getattr(self.calls, old)
        return await fn(*args)

    def now(self, chat_id: int) -> Track | None:
        q = self.queues.get(chat_id)
        return q[0] if q else None

    def files_in_use(self) -> set[str]:
        return {t.path for q in self.queues.values() for t in q if t.path and not t.path.startswith("http")}

    async def ensure_assistant(self, chat_id: int) -> None:
        """Pastikan akun assistant ada di grup; kalau belum, join lewat link undangan bot."""
        if chat_id in self.joined:
            return
        try:
            await self.assistant.get_chat_member(chat_id, "me")
            self.joined.add(chat_id)
            return
        except Exception:
            pass
        try:
            link = await self.bot.export_chat_invite_link(chat_id)
        except Exception as e:
            raise VoiceChatError(
                "Assistant belum ada di grup, jadikan bot admin (izin *Undang pengguna*) "
                "atau tambahkan akun assistant secara manual"
            ) from e
        try:
            await self.assistant.join_chat(link)
        except Exception as e:
            if "USER_ALREADY_PARTICIPANT" not in str(e):
                raise VoiceChatError("Akun assistant gagal masuk grup (mungkin dibanned)") from e
        self.joined.add(chat_id)

    # ---------- kontrol ----------
    @staticmethod
    def _video_params():
        if VideoQuality is None:
            return None
        names = {
            360: ["SD_360p"],
            480: ["SD_480p"],
            720: ["HD_720p"],
            1080: ["FHD_1080p"],
        }.get(config.VIDEO_QUALITY, ["SD_480p"])
        for name in names + ["SD_480p"]:
            if hasattr(VideoQuality, name):
                return getattr(VideoQuality, name)
        return None

    def video_chats(self, exclude: int | None = None) -> int:
        """Jumlah grup yang sedang/akan streaming video."""
        return sum(
            1 for cid, q in self.queues.items() if cid != exclude and any(t.video for t in q)
        )

    def video_slot_free(self, chat_id: int) -> bool:
        if not config.MAX_VIDEO_CHATS:
            return True
        q = self.queues.get(chat_id) or []
        if any(t.video for t in q):
            return True
        return self.video_chats(exclude=chat_id) < config.MAX_VIDEO_CHATS

    async def _play(self, chat_id: int, track: Track) -> None:
        if not track.path and track.query:
            # lagu playlist: baru diunduh saat gilirannya tiba
            fetched = await downloader.fetch(track.query, video=track.video)
            track.path = fetched.path
            track.duration = fetched.duration or track.duration
            track.url = fetched.url
        mode = "video" if track.video else "audio"
        if self.call_mode.get(chat_id) and self.call_mode[chat_id] != mode:
            # ganti audio <-> video: keluar dulu lalu masuk lagi, supaya Telegram
            # tahu kamera assistant menyala/mati (kalau tidak, video tidak tampil)
            log.info("Ganti mode %s -> %s di %s, masuk ulang", self.call_mode[chat_id], mode, chat_id)
            try:
                await self._calls("leave_call", "leave_group_call", chat_id)
            except Exception:
                pass
            self.call_mode.pop(chat_id, None)
            await asyncio.sleep(1.5)
        log.info("Memutar %s di %s: %s", "VIDEO" if track.video else "audio", chat_id, track.path[:120])
        if track.video:
            kwargs = {"audio_parameters": AudioQuality.HIGH}
            vp = self._video_params()
            if vp is not None:
                kwargs["video_parameters"] = vp
            required = getattr(MediaStream.Flags, "REQUIRED", None)
            if required is not None:
                kwargs["video_flags"] = required  # wajib ada gambar, jangan diam-diam audio saja
            if track.stream_audio:
                kwargs["audio_path"] = track.stream_audio
            if track.headers:
                kwargs["headers"] = track.headers
            try:
                stream = MediaStream(track.path, **kwargs)
            except TypeError:
                kwargs.pop("headers", None)
                stream = MediaStream(track.path, **kwargs)
        else:
            stream = MediaStream(
                track.path,
                audio_parameters=AudioQuality.HIGH,
                video_flags=MediaStream.Flags.IGNORE,
            )
        try:
            await self.calls.play(chat_id, stream)
        except Exception as e:
            no_call = "NoActive" in type(e).__name__ or "GROUPCALL" in str(e).upper()
            if track.path.startswith("http") and track.url and not no_call:
                # stream langsung gagal: unduh dulu lalu coba sekali lagi
                log.warning("Stream langsung gagal (%s), mengunduh video dulu", e)
                fetched = await downloader.fetch(track.url, video=True, stream=False)
                track.path, track.stream_audio, track.headers = fetched.path, "", None
                return await self._play(chat_id, track)
            name = type(e).__name__
            if "NoActive" in name or "GROUPCALL" in str(e).upper():
                raise VoiceChatError(
                    "Voice chat belum aktif, mulai voice chat dulu, atau jadikan akun assistant "
                    "admin dengan izin *Kelola obrolan suara*"
                ) from e
            raise
        self.call_mode[chat_id] = mode
        self.paused.discard(chat_id)

    async def enqueue(self, chat_id: int, track: Track) -> int:
        """Masukkan lagu. Return 0 kalau langsung diputar, selain itu posisi antrean."""
        async with self.locks[chat_id]:
            q = self.queues[chat_id]
            q.append(track)
            if len(q) == 1:
                try:
                    await self._play(chat_id, track)
                except Exception:
                    q.clear()
                    raise
                return 0
            return len(q) - 1

    async def _advance(self, chat_id: int) -> Track | None:
        async with self.locks[chat_id]:
            q = self.queues.get(chat_id)
            if q:
                q.pop(0)
            while q:
                try:
                    await self._play(chat_id, q[0])
                    return q[0]
                except Exception:
                    log.exception("Gagal memutar %s, lanjut lagu berikutnya", q[0].title)
                    q.pop(0)
            self.queues.pop(chat_id, None)
            await self._leave(chat_id)
            return None

    async def skip(self, chat_id: int) -> Track | None:
        return await self._advance(chat_id)

    def remember_np(self, chat_id: int, msg) -> None:
        """Catat pesan 'Sekarang diputar' supaya bisa dihapus saat /end."""
        if msg is not None and getattr(msg, "id", None):
            self.np_msgs[chat_id].append(msg.id)

    async def clear_np(self, chat_id: int) -> None:
        ids = self.np_msgs.pop(chat_id, [])
        if not ids:
            return
        try:
            await self.bot.delete_messages(chat_id, ids)
        except Exception:
            pass

    async def stop(self, chat_id: int) -> None:
        async with self.locks[chat_id]:
            self.queues.pop(chat_id, None)
            await self._leave(chat_id)
        await self.clear_np(chat_id)

    async def refresh(self, chat_id: int) -> None:
        """Reset total untuk satu grup: kosongkan antrean, keluar VC, lupakan cache assistant."""
        async with self.locks[chat_id]:
            self.queues.pop(chat_id, None)
            self.paused.discard(chat_id)
            await self._leave(chat_id)
        await self.clear_np(chat_id)
        self.joined.discard(chat_id)
        await self.ensure_assistant(chat_id)

    async def pause(self, chat_id: int) -> bool:
        if not self.now(chat_id) or chat_id in self.paused:
            return False
        await self._calls("pause", "pause_stream", chat_id)
        self.paused.add(chat_id)
        return True

    async def resume(self, chat_id: int) -> bool:
        if not self.now(chat_id) or chat_id not in self.paused:
            return False
        await self._calls("resume", "resume_stream", chat_id)
        self.paused.discard(chat_id)
        return True

    async def _leave(self, chat_id: int) -> None:
        self.paused.discard(chat_id)
        self.call_mode.pop(chat_id, None)
        try:
            await self._calls("leave_call", "leave_group_call", chat_id)
        except Exception:
            pass

    @staticmethod
    async def _delete_later(msg, delay: int) -> None:
        await asyncio.sleep(delay)
        try:
            await msg.delete()
        except Exception:
            pass

    # ---------- event ----------
    async def _on_stream_end(self, _client, update) -> None:
        stream_type = getattr(update, "stream_type", None)
        if stream_type is not None and "VIDEO" in str(stream_type).upper():
            return
        chat_id = update.chat_id
        nxt = await self._advance(chat_id)
        text = (
            f"{'🎬' if nxt.video else '▶️'} **Sekarang diputar:** {nxt.title} ({fmt_duration(nxt.duration)})\n"
            f"Diminta oleh: {nxt.requested_by}"
            if nxt
            else "✅ Antrean habis, keluar dari voice chat"
        )
        markup = (
            InlineKeyboardMarkup([[InlineKeyboardButton("CLOSE", callback_data="close")]])
            if nxt else None
        )
        try:
            sent = await self.bot.send_message(chat_id, emoji.apply(text), reply_markup=markup)
            if nxt:
                self.remember_np(chat_id, sent)
            if not nxt:
                asyncio.create_task(self._delete_later(sent, 10))
        except FloodWait as e:
            await asyncio.sleep(e.value)
        except Exception:
            log.exception("Gagal kirim info lagu")
