#!/bin/sh
# Pindahkan port SSH ke 2222 (IDCloudHost memblokir port 22).
# Jalankan:  sudo sh ssh.sh
set -e
PORT=2222

if [ "$(id -u)" != "0" ]; then
  echo "Jalankan dengan sudo:  sudo sh ssh.sh"
  exit 1
fi

cp /etc/ssh/sshd_config /etc/ssh/sshd_config.bak
if grep -qE '^#?Port ' /etc/ssh/sshd_config; then
  sed -i -E "s/^#?Port .*/Port $PORT/" /etc/ssh/sshd_config
else
  echo "Port $PORT" >> /etc/ssh/sshd_config
fi

# Ubuntu 22.10+ memakai ssh.socket untuk port SSH
if systemctl list-unit-files ssh.socket >/dev/null 2>&1 && systemctl is-enabled ssh.socket >/dev/null 2>&1; then
  systemctl daemon-reload
  systemctl restart ssh.socket
fi
systemctl restart ssh 2>/dev/null || systemctl restart sshd

# Izinkan port di ufw kalau ufw aktif
if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow $PORT/tcp
fi

echo ""
if ss -ltn | grep -q ":$PORT "; then
  echo "✅ SSH sekarang aktif di port $PORT."
  echo "   Di Termius: Edit host -> Port: $PORT"
else
  echo "❌ SSH belum terdengar di port $PORT. Kirim screenshot ini ke Claude."
  ss -ltn | grep -i ssh || ss -ltn
fi
