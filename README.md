# Bot Musik Telegram

Fitur:
- `/song <judul/link>`: kirim lagu sebagai MP3 (chat pribadi dan grup)
- `/play <judul/link>`: putar audio di voice chat grup, dengan antrean per grup
- Link Spotify (lagu, album, playlist) bisa dipakai di `/play`, `/vplay`, `/song`: judul dan artis dibaca dari Spotify lalu dicari di YouTube
- `/vplay <judul/link>`: putar video di video chat grup (kualitas diatur lewat `VIDEO_QUALITY`)
- `/pause` `/resume` `/skip` `/end` `/queue`, plus tombol kontrol
- Cache lagu, file lama dihapus otomatis, yt-dlp ter-update tiap restart, auto-restart lewat Docker

## Yang perlu disiapkan
1. **BOT_TOKEN**: buat bot di @BotFather.
2. **API_ID dan API_HASH**: login di https://my.telegram.org, buka *API development tools*.
3. **Akun assistant** (untuk voice chat): pakai akun Telegram **cadangan**, bukan akun utama.

## Pasang di VPS (lewat Termius)

```bash
git clone https://github.com/0x0chaa/botmusik.git
cd botmusik
cp .env.example .env
nano .env        # isi API_ID, API_HASH, BOT_TOKEN, lalu simpan: Ctrl+O, Enter, Ctrl+X
docker compose build
```

Buat session akun assistant:
```bash
docker compose run --rm bot python gen_session.py
```
Masukkan nomor akun assistant dan kode OTP. Session string akan muncul di layar dan juga dikirim ke *Pesan Tersimpan* akun itu. Salin ke `SESSION_STRING=` di file `.env`.

Jalankan bot:
```bash
docker compose up -d
docker compose logs -f     # lihat log, keluar dengan Ctrl+C
```

## Supaya bisa memutar di voice chat grup
- Tambahkan bot ke grup dan jadikan **admin** dengan izin **Undang pengguna**. Akun assistant akan otomatis masuk grup.
- **Mulai voice chat** di grup, atau jadikan akun assistant admin dengan izin **Kelola obrolan suara**.

## Pengaturan video
Tambahkan ke `.env` (opsional):
```
VIDEO_QUALITY=480      # 360 / 480 / 720 / 1080
MAX_VIDEO_CHATS=4      # grup yang boleh streaming video bersamaan
```
Untuk 4 CPU, 480p–720p di sekitar 4 grup masih aman. Setelah mengubah `.env`, jalankan `docker compose up -d`.

## Kalau muncul error "YouTube memblokir server"
IP VPS kadang diblokir YouTube. Solusinya:
1. Di browser (bisa juga Kiwi Browser di HP), login YouTube memakai akun **cadangan**.
2. Pakai ekstensi *Get cookies.txt LOCALLY* untuk mengekspor cookies YouTube.
3. Simpan isinya ke `data/cookies.txt` di VPS (`nano data/cookies.txt`, lalu tempel).
4. Jalankan `docker compose restart`.

## Perintah perawatan
```bash
git pull && docker compose up -d --build   # update kode
docker compose restart                     # restart (sekaligus update yt-dlp)
docker compose down                        # matikan
```
