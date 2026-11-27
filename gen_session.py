"""Buat SESSION_STRING untuk akun assistant (akun Telegram cadangan, bukan akun utama).

Jalankan di VPS:  docker compose run --rm bot python gen_session.py
"""
import asyncio
import os

from pyrogram import Client


async def main() -> None:
    api_id = os.environ.get("API_ID") or input("API_ID: ")
    api_hash = os.environ.get("API_HASH") or input("API_HASH: ")
    print("\nLogin pakai nomor akun ASSISTANT (format +62...).\n")
    async with Client("gen", api_id=int(api_id), api_hash=api_hash, in_memory=True) as app:
        session = await app.export_session_string()
        try:
            await app.send_message("me", f"SESSION_STRING bot musik:\n\n`{session}`\n\nJangan dibagikan ke siapa pun!")
            print("\n✅ Session string sudah dikirim ke 'Pesan Tersimpan' akun assistant.")
        except Exception:
            pass
        print("\nSESSION_STRING:\n")
        print(session)


asyncio.run(main())
