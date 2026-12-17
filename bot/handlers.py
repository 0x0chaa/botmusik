import asyncio
import re
import logging
import os

from pyrogram import Client, filters
from pyrogram.enums import ChatMemberStatus
from pyrogram.errors import FloodWait
from pyrogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from . import config, downloader, emoji, spotify
from .downloader import DownloadError, Track, fmt_duration
from .player import Player, VoiceChatError

log = logging.getLogger(__name__)

HELP = (
    "🎵 **Bot Musik**\n\n"
    "**Kirim lagu (MP3)** — bisa di chat pribadi & grup\n"
    "`/song <judul / link>`\n\n"
    "**Voice chat grup**\n"
    "`/play <judul / link>` — audio, atau balas file audio dengan /play\n"
    "`/vplay <judul / link>` — video, atau balas file video dengan /vplay\n"
    "`/pause` `/resume` `/skip` `/end` `/queue`\n\n"
    "Contoh: `/song tulus hati-hati di jalan`"
)

CONTROLS = InlineKeyboardMarkup(
    [[
        InlineKeyboardButton("▶️", callback_data="resume"),
        InlineKeyboardButton("⏩️", callback_data="skip"),
        InlineKeyboardButton("⏸️", callback_data="pause"),
        InlineKeyboardButton("⏹️", callback_data="stop"),
    ], [
        InlineKeyboardButton("CLOSE", callback_data="close"),
    ]]
)


# VPS tidak punya IPv6: paksa koneksi ke Bot API Telegram lewat IPv4
import socket as _socket

_orig_getaddrinfo = _socket.getaddrinfo


def _getaddrinfo_v4_first(host, *args, **kwargs):
    res = _orig_getaddrinfo(host, *args, **kwargs)
    if host == "api.telegram.org":
        v4 = [r for r in res if r[0] == _socket.AF_INET]
        return v4 or res
    return res


_socket.getaddrinfo = _getaddrinfo_v4_first

CLOSE_ONLY = InlineKeyboardMarkup([[InlineKeyboardButton("CLOSE", callback_data="close")]])

STYLED_CONTROLS = {
    "inline_keyboard": [
        [
            {"text": "▶️", "callback_data": "resume", "style": "success"},
            {"text": "⏩️", "callback_data": "skip", "style": "primary"},
            {"text": "⏸️", "callback_data": "pause"},
            {"text": "⏹️", "callback_data": "stop", "style": "danger"},
        ],
        [{"text": "CLOSE", "callback_data": "close"}],
    ]
}


def _md_to_html(text: str) -> str:
    """Ubah teks markdown sederhana (**tebal**, mention) ke HTML untuk Bot API."""
    import html as _html

    t = _html.escape(text, quote=False)
    t = re.sub(r"\[([^\]]+)\]\((tg://user\?id=\d+)\)", r'<a href="\2">\1</a>', t)
    t = re.sub(r'&lt;emoji id="(\d+)"&gt;(.*?)&lt;/emoji&gt;', r'<tg-emoji emoji-id="\1">\2</tg-emoji>', t)
    t = re.sub(r'&lt;a href=["\']?(tg://user\?id=\d+)["\']?&gt;(.*?)&lt;/a&gt;', r'<a href="\1">\2</a>', t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t, flags=re.S)
    return t


def _bot_api_edit(chat_id: int, message_id: int, text: str) -> None:
    """Edit teks + tombol berwarna sekaligus lewat Bot API resmi (Pyrofork belum mendukung warna)."""
    import json
    import urllib.request

    body = json.dumps({
        "chat_id": chat_id,
        "message_id": message_id,
        "text": _md_to_html(emoji.apply(text)),
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
        "reply_markup": STYLED_CONTROLS,
    }).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{config.BOT_TOKEN}/editMessageText",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        resp.read()


async def _show_controls(msg, text: str) -> None:
    """Tampilkan pesan lagu + tombol. Berwarna kalau bisa, tombol biasa kalau gagal."""
    if msg is None:
        return
    if config.COLOR_BUTTONS:
        try:
            await asyncio.to_thread(_bot_api_edit, msg.chat.id, msg.id, text)
            return
        except Exception as e:
            log.warning("Tombol berwarna gagal, pakai tombol biasa: %s", e)
    await _safe(msg.edit, text, reply_markup=CONTROLS, disable_web_page_preview=True)


def _query(m: Message) -> str:
    parts = (m.text or "").split(None, 1)
    return parts[1].strip() if len(parts) > 1 else ""


def _name(user) -> str:
    if not user:
        return "Anonim"
    return user.mention if hasattr(user, "mention") else (user.first_name or "Anonim")


async def _safe(coro_fn, *args, **kwargs):
    """Jalankan aksi Telegram, tunggu otomatis kalau kena FloodWait."""
    # pasang emoji premium (kecuali notifikasi tombol, yang tidak mendukungnya)
    if args and isinstance(args[0], str) and getattr(coro_fn, "__name__", "") != "answer":
        args = (emoji.apply(args[0]),) + args[1:]
    for _ in range(3):
        try:
            return await coro_fn(*args, **kwargs)
        except FloodWait as e:
            await asyncio.sleep(e.value + 1)
    return None


async def _delete_cmd(m: Message) -> None:
    """Hapus pesan perintah pengguna di grup (bot harus admin dengan izin Hapus pesan)."""
    if not config.DELETE_COMMANDS or m.chat.type.name == "PRIVATE":
        return
    try:
        await m.delete()
    except Exception:
        pass  # bot bukan admin / tidak punya izin hapus pesan


async def _can_control(client: Client, chat_id: int, user_id: int, player: Player) -> bool:
    current = player.now(chat_id)
    if current and current.requester_id == user_id:
        return True
    if config.OWNER_ID and user_id == config.OWNER_ID:
        return True
    try:
        member = await client.get_chat_member(chat_id, user_id)
        return member.status in (ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR)
    except Exception:
        return False


def register(bot: Client, player: Player | None) -> None:
    os.makedirs(config.DOWNLOAD_DIR, exist_ok=True)

    @bot.on_message(filters.command("ping"))
    async def ping(_, m: Message):
        import time as _time

        start = _time.monotonic()
        sent = await _safe(m.reply, "🏓 Pong!")
        ms = int((_time.monotonic() - start) * 1000)
        if ms < 300:
            mutu = "cepat"
        elif ms < 1000:
            mutu = "normal"
        else:
            mutu = "lambat"
        active = len(player.queues) if player else 0
        if sent:
            await _safe(
                sent.edit,
                f"🏓 Pong! Bot aktif\n"
                f"⚡ Ping: {ms} ms ({mutu})\n"
                f"🔊 Voice chat aktif: {active}",
            )

    # ---------------- /song : kirim MP3 ----------------
    @bot.on_message(filters.command(["song", "mp3"]))
    async def song(_, m: Message):
        query = _query(m)
        if not query:
            return await _safe(m.reply, "Ketik judul atau link, contoh: `/song noah separuh aku`")
        status = await _safe(m.reply, "Mencari lagu... 🔎")
        await _delete_cmd(m)
        try:
            if spotify.is_spotify(query):
                _, items = await asyncio.to_thread(spotify.resolve, query, 1)
                query = items[0]["query"]
            track = await downloader.fetch(query, as_mp3=True)
        except spotify.SpotifyError as e:
            return await _safe(status.edit, f"❌ {e}")
        except DownloadError as e:
            return await _safe(status.edit, f"❌ {e}")
        except Exception:
            log.exception("song error")
            return await _safe(status.edit, "❌ Terjadi kesalahan, coba lagi")
        await _safe(status.edit, "📤 Mengirim...")
        try:
            await _safe(
                m.reply_audio,
                track.path,
                title=track.title,
                performer=track.uploader,
                duration=track.duration,
                caption=f"🎵 {track.title}\n⏱ {fmt_duration(track.duration)}",
            )
            await _safe(status.delete)
        except Exception:
            log.exception("kirim audio gagal")
            await _safe(status.edit, "❌ Gagal mengirim file")

    # ---------------- voice chat ----------------
    if player is None:
        @bot.on_message(filters.command(["play", "p", "vplay", "vp", "pause", "resume", "skip", "end", "queue", "refresh"]))
        async def no_vc(_, m: Message):
            await _safe(m.reply, "Fitur voice chat belum aktif (SESSION_STRING belum diisi), pakai /song dulu")
        return

    async def _start_play(client: Client, m: Message, video: bool):
        chat_id = m.chat.id
        reply = m.reply_to_message
        if video:
            media = reply and (reply.video or reply.document)
        else:
            media = reply and (reply.audio or reply.voice or reply.document)
        query = _query(m)
        cmd = "/vplay" if video else "/play"
        if not media and not query:
            return await _safe(m.reply, f"Ketik judul/link, atau balas file {'video' if video else 'audio'}. Contoh: `{cmd} dewa 19 kangen`")
        if video and not player.video_slot_free(chat_id):
            return await _safe(
                m.reply,
                f"⏳ Server sedang streaming video di {config.MAX_VIDEO_CHATS} grup lain. "
                "Coba lagi nanti, atau pakai /play untuk audio saja",
            )

        status = await _safe(m.reply, "Menyiapkan video... 🔎" if video else "Menyiapkan lagu... 🔎")
        await _delete_cmd(m)
        if not media and spotify.is_spotify(query):
            return await _play_spotify(m, status, query, video)
        try:
            await player.ensure_assistant(chat_id)
            if media:
                path = await client.download_media(reply, file_name=config.DOWNLOAD_DIR + "/")
                title = getattr(media, "title", None) or getattr(media, "file_name", None) or ("Video Telegram" if video else "Audio Telegram")
                track = Track(title=title, duration=getattr(media, "duration", 0) or 0, path=path, video=video)
            else:
                track = await downloader.fetch(query, video=video)
            track.requested_by = _name(m.from_user)
            track.requester_id = m.from_user.id if m.from_user else 0
            pos = await player.enqueue(chat_id, track)
        except (DownloadError, VoiceChatError) as e:
            return await _safe(status.edit, f"❌ {e}")
        except Exception:
            log.exception("play error")
            return await _safe(status.edit, "❌ Gagal memutar, coba lagi sebentar")

        icon = "🎬" if video else "▶️"
        if pos == 0:
            text = (
                f"{icon} **Sekarang diputar:** {track.title}\n"
                f"⏱ {fmt_duration(track.duration)} • Diminta oleh: {track.requested_by}"
            )
        else:
            text = f"➕ **Masuk antrean #{pos}:** {icon} {track.title} ({fmt_duration(track.duration)})"
            return await _safe(status.edit, text, reply_markup=CLOSE_ONLY, disable_web_page_preview=True)
        await _show_controls(status, text)
        player.remember_np(chat_id, status)

    async def _play_spotify(m: Message, status: Message, url: str, video: bool):
        chat_id = m.chat.id
        requester = _name(m.from_user)
        requester_id = m.from_user.id if m.from_user else 0
        try:
            await player.ensure_assistant(chat_id)
            name, items = await asyncio.to_thread(spotify.resolve, url, config.MAX_PLAYLIST)
        except (spotify.SpotifyError, VoiceChatError) as e:
            return await _safe(status.edit, f"❌ {e}")
        except Exception:
            log.exception("spotify error")
            return await _safe(status.edit, "❌ Gagal membaca link Spotify")

        await _safe(status.edit, f"🎧 Spotify: **{name}** ({len(items)} lagu), mencari di YouTube...")
        # lagu pertama diunduh sekarang (cari yang berhasil), sisanya diunduh saat gilirannya
        first_pos = None
        rest = items
        for i, it in enumerate(items):
            try:
                track = await downloader.fetch(it["query"], video=video)
            except DownloadError:
                continue
            track.requested_by, track.requester_id = requester, requester_id
            try:
                first_pos = await player.enqueue(chat_id, track)
            except VoiceChatError as e:
                return await _safe(status.edit, f"❌ {e}")
            except Exception:
                log.exception("spotify play error")
                return await _safe(status.edit, "❌ Gagal memutar, coba lagi sebentar")
            rest = items[i + 1:]
            first = track
            break
        if first_pos is None:
            return await _safe(status.edit, "❌ Tidak ada lagu dari Spotify yang ketemu di YouTube")

        for it in rest:
            lazy = Track(
                title=it["title"], duration=it["duration"], path="", query=it["query"],
                video=video, requested_by=requester, requester_id=requester_id,
            )
            await player.enqueue(chat_id, lazy)

        icon = "🎬" if video else "▶️"
        head = (
            f"{icon} **Sekarang diputar:** {first.title}"
            if first_pos == 0
            else f"➕ **Masuk antrean #{first_pos}:** {first.title}"
        )
        extra = f"\n📃 +{len(rest)} lagu lagi dari **{name}** masuk antrean" if rest else ""
        msg = head + extra + f"\nDiminta oleh: {requester}"
        if first_pos == 0:
            await _show_controls(status, msg)
            player.remember_np(chat_id, status)
        else:
            await _safe(status.edit, msg, reply_markup=CLOSE_ONLY, disable_web_page_preview=True)

    @bot.on_message(filters.command(["play", "p"]) & filters.group)
    async def play(client: Client, m: Message):
        await _start_play(client, m, video=False)

    @bot.on_message(filters.command(["vplay", "vp"]) & filters.group)
    async def vplay(client: Client, m: Message):
        await _start_play(client, m, video=True)

    async def _control(client: Client, chat_id: int, user_id: int, action: str) -> str:
        if not player.now(chat_id):
            return "Tidak ada lagu yang diputar"
        if action != "queue" and not await _can_control(client, chat_id, user_id, player):
            return "Hanya admin atau yang request lagu ini yang bisa mengatur"
        if action == "pause":
            return "⏸ Dijeda" if await player.pause(chat_id) else "Sudah dijeda"
        if action == "resume":
            return "▶️ Dilanjutkan" if await player.resume(chat_id) else "Lagu tidak sedang dijeda"
        if action == "skip":
            nxt = await player.skip(chat_id)
            return f"⏭ Dilewati, sekarang: {nxt.title}" if nxt else "⏭ Dilewati, antrean habis"
        if action == "stop":
            await player.stop(chat_id)
            return "Dihentikan & antrean dikosongkan ⏹"
        return ""

    @bot.on_message(filters.command(["pause", "resume", "skip", "end"]) & filters.group)
    async def control_cmd(client: Client, m: Message):
        uid = m.from_user.id if m.from_user else 0
        try:
            action = m.command[0].lower()
            text = await _control(client, m.chat.id, uid, "stop" if action == "end" else action)
        except Exception:
            log.exception("control error")
            text = "❌ Gagal, coba lagi"
        markup = CLOSE_ONLY if text.startswith("⏭") else None
        sent = await _safe(m.reply, text, reply_markup=markup)
        await _delete_cmd(m)
        if sent and "Dihentikan" in text:
            asyncio.create_task(_delete_later(sent, 7))

    @bot.on_callback_query(filters.regex(r"^(pause|resume|skip|stop)$"))
    async def control_btn(client: Client, cq: CallbackQuery):
        try:
            text = await _control(client, cq.message.chat.id, cq.from_user.id, cq.data)
        except Exception:
            log.exception("button error")
            text = "Gagal, coba lagi"
        await _safe(cq.answer, text[:190], show_alert=False)

    async def _delete_later(msg: Message, delay: int = 10) -> None:
        await asyncio.sleep(delay)
        try:
            await msg.delete()
        except Exception:
            pass

    @bot.on_callback_query(filters.regex(r"^close$"))
    async def close_btn(client: Client, cq: CallbackQuery):
        chat_id = cq.message.chat.id
        if not await _can_control(client, chat_id, cq.from_user.id, player):
            return await _safe(cq.answer, "Hanya admin atau yang request lagu ini yang bisa menutup", show_alert=False)
        text = f"❎️ **Close by :** {_name(cq.from_user)}"
        try:
            await cq.message.edit_text(emoji.apply(text), reply_markup=None)
        except Exception:
            pass
        await _safe(cq.answer)
        asyncio.create_task(_delete_later(cq.message, 10))

    @bot.on_message(filters.command(["refresh", "reload"]) & filters.group)
    async def refresh_cmd(client: Client, m: Message):
        uid = m.from_user.id if m.from_user else 0
        is_admin = False
        if config.OWNER_ID and uid == config.OWNER_ID:
            is_admin = True
        else:
            try:
                member = await client.get_chat_member(m.chat.id, uid)
                is_admin = member.status in (ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR)
            except Exception:
                pass
        if not is_admin:
            await _safe(m.reply, "Hanya admin grup yang bisa memakai /refresh")
            return await _delete_cmd(m)
        status = await _safe(m.reply, "🔄 Me-refresh Lyra...")
        await _delete_cmd(m)
        try:
            await player.refresh(m.chat.id)
            text = (
                "✅ **Lyra sudah di-refresh.**\n"
                "Antrean dikosongkan, asisten keluar dari voice chat, dan koneksi dicek ulang\n"
                "Silakan /play lagi"
            )
        except VoiceChatError as e:
            text = f"⚠️ Antrean sudah dikosongkan, tapi: {e}"
        except Exception:
            log.exception("refresh error")
            text = "⚠️ Antrean sudah dikosongkan, tapi pengecekan asisten gagal, coba /play"
        await _safe(status.edit, text)

    PER_PAGE = 10

    def _queue_page(chat_id: int, page: int):
        q = player.queues.get(chat_id) or []
        if not q:
            return "Antrean kosong", None
        waiting = q[1:]
        pages = max(1, (len(waiting) + PER_PAGE - 1) // PER_PAGE)
        page = max(0, min(page, pages - 1))
        start = page * PER_PAGE
        chunk = waiting[start:start + PER_PAGE]

        now = q[0]
        lines = [
            f"{'🎬' if now.video else '▶️'} **Sekarang diputar:** {now.title} ({fmt_duration(now.duration)})",
            "",
        ]
        if waiting:
            lines.append(f"📃 **Antrean** ({len(waiting)} lagu)")
            lines += [
                f"{start + i}. {'🎬 ' if t.video else ''}{t.title} ({fmt_duration(t.duration)})"
                for i, t in enumerate(chunk, 1)
            ]
        else:
            lines.append("Tidak ada lagu lain di antrean")

        buttons = []
        if page > 0:
            buttons.append(InlineKeyboardButton(
                f"⬅️ {start - PER_PAGE + 1}–{start}", callback_data=f"q:{page - 1}"))
        if page < pages - 1:
            nxt_start = start + PER_PAGE + 1
            nxt_end = min(start + 2 * PER_PAGE, len(waiting))
            buttons.append(InlineKeyboardButton(
                f"{nxt_start}–{nxt_end} ➡️", callback_data=f"q:{page + 1}"))
        rows = [buttons] if buttons else []
        rows.append([InlineKeyboardButton("CLOSE", callback_data="close")])
        return "\n".join(lines), InlineKeyboardMarkup(rows)

    @bot.on_message(filters.command(["queue", "q"]) & filters.group)
    async def queue(_, m: Message):
        text, markup = _queue_page(m.chat.id, 0)
        await _safe(m.reply, text, reply_markup=markup, disable_web_page_preview=True)
        await _delete_cmd(m)

    @bot.on_callback_query(filters.regex(r"^q:\d+$"))
    async def queue_page_btn(_, cq: CallbackQuery):
        page = int(cq.data.split(":")[1])
        text, markup = _queue_page(cq.message.chat.id, page)
        try:
            await cq.message.edit_text(text, reply_markup=markup, disable_web_page_preview=True)
        except Exception:
            pass
        await _safe(cq.answer)
