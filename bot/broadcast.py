"""Pencatatan grup + /broadcast (khusus owner)."""
import asyncio
import logging

from pyrogram import Client, filters
from pyrogram.errors import FloodWait
from pyrogram.types import Message

from . import chats, config

log = logging.getLogger(__name__)

# error yang berarti bot sudah tidak ada / tidak bisa kirim di grup itu
_GONE = (
    "CHAT_WRITE_FORBIDDEN", "CHANNEL_PRIVATE", "PEER_ID_INVALID", "CHANNEL_INVALID",
    "CHAT_ID_INVALID", "USER_NOT_PARTICIPANT", "CHAT_ADMIN_REQUIRED", "USER_BANNED_IN_CHANNEL",
    "CHAT_RESTRICTED", "CHAT_SEND_PLAIN_FORBIDDEN",
)


def _is_owner(m: Message) -> bool:
    return bool(config.OWNER_ID and m.from_user and m.from_user.id == config.OWNER_ID)


def register(bot: Client) -> None:
    @bot.on_message(filters.group, group=-1)
    async def remember_group(_, m: Message):
        chats.add(m.chat.id)

    @bot.on_message(filters.command(["broadcast", "bc"]))
    async def broadcast(client: Client, m: Message):
        if not config.OWNER_ID:
            return await m.reply("Isi OWNER_ID di .env dulu (cek ID kamu di @userinfobot).")
        if not _is_owner(m):
            return
        parts = (m.text or "").split(None, 1)
        text = parts[1].strip() if len(parts) > 1 else ""
        src = m.reply_to_message
        if not text and not src:
            return await m.reply(
                "Cara pakai:\n"
                "• `/broadcast teks pengumuman`\n"
                "• atau balas pesan (teks/foto/video) dengan `/broadcast`"
            )

        targets = chats.all_chats()
        if not targets:
            return await m.reply("Belum ada grup yang tercatat.")
        status = await m.reply(f"📢 Mengirim ke {len(targets)} grup...")

        ok = fail = removed = 0
        for i, chat_id in enumerate(targets, 1):
            for _ in range(2):
                try:
                    if src and not text:
                        await src.copy(chat_id)
                    else:
                        await client.send_message(chat_id, text, disable_web_page_preview=True)
                    ok += 1
                    break
                except FloodWait as e:
                    await asyncio.sleep(e.value + 1)
                except Exception as e:
                    err = str(e).upper()
                    if any(code in err for code in _GONE):
                        chats.remove(chat_id)
                        removed += 1
                    else:
                        log.warning("Broadcast ke %s gagal: %s", chat_id, e)
                    fail += 1
                    break
            await asyncio.sleep(0.5)  # jaga supaya tidak kena limit Telegram
            if i % 20 == 0:
                try:
                    await status.edit(f"📢 Mengirim... {i}/{len(targets)}")
                except Exception:
                    pass

        await status.edit(
            "✅ **Broadcast selesai**\n"
            f"Terkirim: {ok} grup\n"
            f"Gagal: {fail} grup"
            + (f" ({removed} grup dihapus dari daftar karena bot sudah keluar/dibatasi)" if removed else "")
        )

    @bot.on_message(filters.command("grup"))
    async def count_groups(_, m: Message):
        if _is_owner(m):
            await m.reply(f"📋 Grup tercatat: {len(chats.all_chats())}")
