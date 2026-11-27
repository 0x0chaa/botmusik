#!/bin/sh
# Update yt-dlp tiap kali bot (re)start, supaya tidak rusak saat YouTube berubah
pip install -q -U "yt-dlp[default]" || echo "Update yt-dlp gagal, pakai versi yang ada"
exec python -m bot
