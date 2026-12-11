#!/bin/sh
# Isi file .env dengan tanya-jawab. Jalankan:  sh setup-env.sh
cd "$(dirname "$0")"

ask() {
  # $1 = nama, $2 = penjelasan, $3 = nilai bawaan
  printf "\n%s\n" "$2"
  if [ -n "$3" ]; then printf "%s [%s]: " "$1" "$3"; else printf "%s: " "$1"; fi
  read -r val
  [ -z "$val" ] && val="$3"
  eval "$1=\"\$val\""
}

echo "=== Setup .env bot Lyra ==="
echo "Tempel (paste) nilainya lalu Enter. Kosongkan untuk memakai nilai di [ ]."

ask API_ID "API_ID dari my.telegram.org (angka)" ""
ask API_HASH "API_HASH dari my.telegram.org" ""
ask BOT_TOKEN "BOT_TOKEN dari @BotFather" ""
ask SESSION_STRING "SESSION_STRING akun assistant (cek Pesan Tersimpan akun assistant)" ""
ask OWNER_USERNAME "Username Telegram owner (boleh kosong)" ""
ask UPDATES_URL "Link channel Updates (boleh kosong)" ""
ask SUPPORT_URL "Link grup Support (boleh kosong)" ""

cat > .env <<EOF
API_ID=$API_ID
API_HASH=$API_HASH
BOT_TOKEN=$BOT_TOKEN
SESSION_STRING=$SESSION_STRING
OWNER_ID=
OWNER_USERNAME=$OWNER_USERNAME
UPDATES_URL=$UPDATES_URL
SUPPORT_URL=$SUPPORT_URL
MAX_DURATION_MIN=120
MAX_VIDEO_DURATION_MIN=300
VIDEO_QUALITY=720
MAX_VIDEO_CHATS=4
MAX_PLAYLIST=100
CACHE_HOURS=6
EOF
chmod 600 .env

echo ""
echo "✅ .env tersimpan. Setelan: audio 2 jam, video 5 jam, 720p, 4 grup video, playlist 100."
echo "Jalankan bot:  docker compose up -d"
