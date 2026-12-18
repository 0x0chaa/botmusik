import asyncio
import logging
import os

from pyrogram import Client, idle

from . import broadcast, chats, config, downloader, emoji, handlers, menu

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logging.getLogger("pyrogram").setLevel(logging.WARNING)
# "socket.send() raised exception" membanjiri log saat koneksi putus
logging.getLogger("asyncio").setLevel(logging.ERROR)
logging.getLogger("pytgcalls").setLevel(logging.INFO)
logging.getLogger("ntgcalls").setLevel(logging.INFO)
log = logging.getLogger("botmusik")


async def main() -> None:
    config.check()
    os.makedirs(config.DOWNLOAD_DIR, exist_ok=True)
    chats.load()
    emoji.load()

    bot = Client(
        "bot",
        api_id=config.API_ID,
        api_hash=config.API_HASH,
        bot_token=config.BOT_TOKEN,
        workdir=config.DATA_DIR,
    )
    await bot.start()
    me = await bot.get_me()
    log.info("Bot @%s aktif", me.username)

    broadcast.register(bot)
    broadcast.register_emoji(bot)

    assistant = None
    player = None
    if config.SESSION_STRING:
        from .player import Player

        assistant = Client(
            "assistant",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=config.SESSION_STRING,
            no_updates=False,
        )
        await assistant.start()
        player = Player(bot, assistant)
        await player.start()
        log.info("Assistant voice chat aktif")
    else:
        log.warning("SESSION_STRING kosong: fitur voice chat nonaktif, /song tetap jalan")

    menu.register(bot, player)
    handlers.register(bot, player)

    async def warmup() -> None:
        """Muat daftar grup assistant di belakang, paling sering sekali sehari
        (memuat semua chat tiap restart memicu limit Telegram)."""
        if not assistant:
            return
        import time as _time

        stamp = os.path.join(config.DATA_DIR, "warmup.ts")
        try:
            if _time.time() - os.path.getmtime(stamp) < 86400:
                log.info("Daftar grup assistant sudah dimuat <24 jam lalu, dilewati")
                return
        except OSError:
            pass
        await asyncio.sleep(60)
        try:
            async for d in assistant.get_dialogs(limit=300):
                if d.chat and d.chat.type.name in ("GROUP", "SUPERGROUP"):
                    chats.add(d.chat.id)
            with open(stamp, "w") as f:
                f.write(str(_time.time()))
            log.info("Daftar grup assistant selesai dimuat")
        except Exception as e:
            log.warning("Gagal memuat daftar chat assistant: %s", e)

    async def watchdog() -> None:
        """Cek koneksi bot ke Telegram. Restart hanya kalau benar-benar macet lama.
        FloodWait / transport flood BUKAN koneksi mati: tunggu saja, jangan restart
        (restart justru menambah permintaan ke Telegram)."""
        from pyrogram.errors import FloodWait

        await asyncio.sleep(600)  # jangan restart di 10 menit pertama
        fails = 0
        while True:
            await asyncio.sleep(120)
            try:
                await asyncio.wait_for(bot.get_me(), 60)
                fails = 0
            except FloodWait as e:
                log.warning("Watchdog: Telegram minta tunggu %ss (bukan koneksi mati)", e.value)
                fails = 0
            except Exception as e:
                fails += 1
                log.warning("Watchdog: koneksi bot bermasalah (%d/5): %s", fails, e)
                if fails >= 5:
                    log.error("Watchdog: koneksi macet >10 menit, bot di-restart otomatis")
                    os._exit(1)

    watch = asyncio.create_task(watchdog())
    warm = asyncio.create_task(warmup())
    log.info("Bot siap menerima perintah")
    cleanup = asyncio.create_task(
        downloader.cleanup_loop(player.files_in_use if player else set)
    )

    await idle()

    cleanup.cancel()
    warm.cancel()
    watch.cancel()
    if assistant:
        await assistant.stop()
    await bot.stop()


if __name__ == "__main__":
    asyncio.run(main())
