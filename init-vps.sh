#!/bin/bash
# Setup otomatis VPS baru untuk Lyra (dijalankan sekali saat VPS pertama kali menyala).
# Dipanggil dari kolom "Initialization script" IDCloudHost:
#   #!/bin/bash
#   curl -fsSL https://raw.githubusercontent.com/0x0chaa/botmusik/main/init-vps.sh | bash
exec > /var/log/lyra-setup.log 2>&1
set -x
PORT=2222

# 1. SSH pindah ke port 2222 (IDCloudHost memblokir port 22)
if grep -qE '^#?Port ' /etc/ssh/sshd_config; then
  sed -i -E "s/^#?Port .*/Port $PORT/" /etc/ssh/sshd_config
else
  echo "Port $PORT" >> /etc/ssh/sshd_config
fi
systemctl daemon-reload
systemctl restart ssh.socket 2>/dev/null || true
systemctl restart ssh 2>/dev/null || systemctl restart sshd
if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow $PORT/tcp
fi

# 2. Docker + git
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y git curl
curl -fsSL https://get.docker.com | sh

# 3. User utama (yang dibuat saat membuat VPS)
# tunggu sebentar kalau user belum dibuat
for i in $(seq 1 30); do
  U=$(getent passwd 1000 | cut -d: -f1)
  [ -n "$U" ] && break
  U=$(ls /home 2>/dev/null | head -1)
  [ -n "$U" ] && id "$U" >/dev/null 2>&1 && break
  U=""
  sleep 10
done
[ -z "$U" ] && U=root
H=$(getent passwd "$U" | cut -d: -f6)
[ "$U" != "root" ] && usermod -aG docker "$U"

# 4. Unduh kode bot & build image (supaya nanti tinggal jalan)
if [ ! -d "$H/botmusik" ]; then
  git clone https://github.com/0x0chaa/botmusik.git "$H/botmusik"
fi
chown -R "$U":"$U" "$H/botmusik"
cd "$H/botmusik" && docker compose build || true

echo "Setup selesai $(date). Lanjut: cd ~/botmusik && sh setup-env.sh" > "$H/SETUP_SELESAI.txt"
chown "$U":"$U" "$H/SETUP_SELESAI.txt"
