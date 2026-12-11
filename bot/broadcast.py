"""Pencatatan grup + /broadcast (khusus owner)."""
import asyncio
import logging

from pyrogram import Client, enums, filters
from pyrogram.errors import FloodWait
from pyrogram.types import Message

from . import chats, config, emoji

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
            return await m.reply("Isi OWNER_ID di .env dulu (cek ID kamu di @userinfobot)")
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
            return await m.reply("Belum ada grup yang tercatat")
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


def _custom_emoji_ids(msg: Message) -> list[str]:
    ids = []
    if not msg:
        return ids
    for ent in (msg.entities or []) + (msg.caption_entities or []):
        if "CUSTOM_EMOJI" in str(getattr(ent, "type", "")).upper() and getattr(ent, "custom_emoji_id", None):
            ids.append(str(ent.custom_emoji_id))
    return ids


def register_emoji(bot: Client) -> None:
    names = ", ".join(f"`{n}`" for n in emoji.DEFAULTS)

    @bot.on_message(filters.command("setemoji") & filters.private)
    async def set_emoji(_, m: Message):
        if not _is_owner(m):
            return
        args = m.command[1:]
        if not args or args[0].lower() not in emoji.DEFAULTS:
            return await m.reply(
                "Cara pakai:\n"
                "`/setemoji nama` lalu tempel 1 emoji premium di pesan yang sama\n"
                "atau balas pesan berisi emoji premium dengan `/setemoji nama`\n"
                "Hapus: `/setemoji nama hapus`\n\n"
                f"Nama yang bisa diatur: {names}\n"
                "Lihat semua: /emoji"
            )
        name = args[0].lower()
        if len(args) > 1 and args[1].lower() in ("hapus", "reset"):
            emoji.set_id(name, None)
            return await m.reply(f"Emoji `{name}` kembali ke emoji biasa {emoji.DEFAULTS[name]}")
        ids = _custom_emoji_ids(m) or _custom_emoji_ids(m.reply_to_message)
        if not ids:
            return await m.reply("Emoji premium tidak ditemukan, tempel emoji premium (bukan emoji biasa)")
        emoji.set_id(name, ids[0])
        try:
            await m.reply(f"Emoji `{name}` diganti: {emoji.tag(name)}")
        except Exception as e:
            log.warning("setemoji %s gagal tampil: %s", name, e)
            emoji.set_id(name, None)
            await m.reply(
                f"Gagal memakai emoji itu untuk `{name}`, dikembalikan ke emoji biasa\n"
                f"Error: {type(e).__name__}: {e}",
                parse_mode=enums.ParseMode.DISABLED,
            )

    @bot.on_message(filters.command("emoji") & filters.private)
    async def list_emoji(_, m: Message):
        if not _is_owner(m):
            return
        aktif = emoji.current()
        lines = ["**Emoji bot**"]
        for name in emoji.DEFAULTS:
            status = "premium" if name in aktif else "biasa"
            lines.append(f"{emoji.tag(name)} `{name}` ({status})")
        lines.append("\nGanti: `/setemoji nama` + emoji premium")
        try:
            await m.reply("\n".join(lines))
        except Exception as e:
            log.warning("/emoji gagal: %s", e)
            plain = [f"{n}: {'premium ' + aktif[n] if n in aktif else 'biasa'}" for n in emoji.DEFAULTS]
            await m.reply(f"Error: {type(e).__name__}: {e}\n\n" + "\n".join(plain), parse_mode=enums.ParseMode.DISABLED)
