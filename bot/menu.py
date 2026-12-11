"""Menu /start dengan tombol-tombol."""
import os
import shutil
import time

from pyrogram import Client, filters
from pyrogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from . import config, emoji

STARTED = time.time()
PHOTO = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "lyra.jpg")

BACK = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Kembali", callback_data="m:home")]])

HELP_TEXT = (
    "📖 **Cara pakai Lyra**\n\n"
    "**Di grup (voice/video chat):**\n"
    "`/play <judul / link>` — putar audio\n"
    "`/vplay <judul / link>` — putar video\n"
    "`/queue` — lihat antrean\n"
    "`/pause` `/resume` `/skip` `/end` — kontrol\n"
    "`/refresh` — reset bot di grup kalau macet (admin)\n\n"
    "**Di mana saja:**\n"
    "`/song <judul / link>` — kirim lagu sebagai MP3\n"
    "`/ping` — cek bot aktif\n\n"
    "**Link yang didukung:** YouTube, Spotify (lagu, album, playlist), SoundCloud, "
    "dan file audio/video Telegram (balas file dengan /play atau /vplay)"
)

SETUP_TEXT = (
    "⚙️ **Pasang Lyra di grupmu**\n\n"
    "1. Ketuk **➕ Tambahkan ke Grup** lalu pilih grup\n"
    "2. Jadikan Lyra **admin** dengan izin *Undang pengguna*\n"
    "3. Mulai **voice chat / video chat** di grup\n"
    "4. Ketik `/play judul lagu` — asisten Lyra akan masuk otomatis\n\n"
    "Tombol kontrol (pause, skip, stop) hanya bisa dipakai admin atau yang request lagu"
)


def _uptime() -> str:
    sec = int(time.time() - STARTED)
    d, sec = divmod(sec, 86400)
    h, sec = divmod(sec, 3600)
    m, _ = divmod(sec, 60)
    return f"{d}h {h}j {m}m" if d else f"{h}j {m}m"


def _home_text(user) -> str:
    name = user.mention if user else "kamu"
    return (
        f"🎵 Hai, {name}!\n\n"
        "**Lyra** memutar musik & video di **voice chat grup**, mengirim lagu sebagai **MP3**, "
        "dan membaca link **YouTube** & **Spotify** — semua dalam satu bot\n\n"
        "Pilih menu di bawah 👇"
    )


def _home_markup(username: str) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton("➕ Tambahkan ke Grup", url=f"https://t.me/{username}?startgroup=true")]]
    links = []
    if config.UPDATES_URL:
        links.append(InlineKeyboardButton("📢 Updates", url=config.UPDATES_URL))
    if config.SUPPORT_URL:
        links.append(InlineKeyboardButton("💬 Support", url=config.SUPPORT_URL))
    if links:
        rows.append(links)
    rows.append([
        InlineKeyboardButton("📖 Bantuan", callback_data="m:help"),
        InlineKeyboardButton("⚙️ Pasang", callback_data="m:setup"),
        InlineKeyboardButton("📊 Statistik", callback_data="m:stats"),
    ])
    last = [InlineKeyboardButton("ℹ️ Tentang", callback_data="m:about")]
    if config.OWNER_USERNAME:
        last.append(InlineKeyboardButton("👤 Owner", url=f"https://t.me/{config.OWNER_USERNAME.lstrip('@')}"))
    last.append(InlineKeyboardButton("❌", callback_data="m:close"))
    rows.append(last)
    return InlineKeyboardMarkup(rows)


def _stats_text(player) -> str:
    active = len(player.queues) if player else 0
    video = player.video_chats() if player else 0
    queued = sum(len(q) for q in player.queues.values()) if player else 0
    try:
        used = sum(e.stat().st_size for e in os.scandir(config.DOWNLOAD_DIR) if e.is_file())
    except OSError:
        used = 0
    try:
        free = shutil.disk_usage(config.DATA_DIR).free
    except OSError:
        free = 0
    gb = 1024 ** 3
    return (
        "📊 **Statistik Lyra**\n\n"
        f"⏱ Aktif sejak: {_uptime()}\n"
        f"🔊 Voice chat aktif: {active}\n"
        f"🎬 Video chat aktif: {video} / {config.MAX_VIDEO_CHATS or '∞'}\n"
        f"📃 Lagu di antrean: {queued}\n"
        f"💾 Cache: {used / gb:.2f} GB • Sisa disk: {free / gb:.1f} GB\n"
        f"📺 Kualitas video: {config.VIDEO_QUALITY}p"
    )


def _about_text(username: str) -> str:
    return (
        "ℹ️ **Tentang Lyra**\n\n"
        f"Bot: @{username}\n"
        "Dibangun dengan Pyrogram, PyTgCalls, yt-dlp & FFmpeg\n"
        "Berjalan 24 jam di server sendiri\n\n"
        f"Batas durasi: audio {config.MAX_DURATION // 60 or '∞'} menit, "
        f"video {config.MAX_VIDEO_DURATION // 60 or '∞'} menit"
    )


async def _edit(msg: Message, text: str, markup: InlineKeyboardMarkup) -> None:
    if msg.photo:
        await msg.edit_caption(emoji.apply(text), reply_markup=markup)
    else:
        await msg.edit_text(emoji.apply(text), reply_markup=markup, disable_web_page_preview=True)


def register(bot: Client, player) -> None:
    @bot.on_message(filters.command("start"))
    async def start(client: Client, m: Message):
        me = client.me or await client.get_me()
        text = _home_text(m.from_user)
        markup = _home_markup(me.username)
        if os.path.isfile(PHOTO):
            try:
                return await m.reply_photo(PHOTO, caption=emoji.apply(text), reply_markup=markup)
            except Exception:
                pass
        await m.reply(emoji.apply(text), reply_markup=markup, disable_web_page_preview=True)

    @bot.on_message(filters.command("help"))
    async def help_cmd(_, m: Message):
        await m.reply(HELP_TEXT, disable_web_page_preview=True)

    @bot.on_callback_query(filters.regex(r"^m:"))
    async def menu_cb(client: Client, cq: CallbackQuery):
        page = cq.data[2:]
        me = client.me or await client.get_me()
        try:
            if page == "close":
                await cq.message.delete()
            elif page == "home":
                await _edit(cq.message, _home_text(cq.from_user), _home_markup(me.username))
            elif page == "help":
                await _edit(cq.message, HELP_TEXT, BACK)
            elif page == "setup":
                await _edit(cq.message, SETUP_TEXT, BACK)
            elif page == "stats":
                await _edit(cq.message, _stats_text(player), BACK)
            elif page == "about":
                await _edit(cq.message, _about_text(me.username), BACK)
        except Exception:
            pass  # misalnya teks sama (MESSAGE_NOT_MODIFIED)
        try:
            await cq.answer()
        except Exception:
            pass
