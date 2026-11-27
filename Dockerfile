FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Deno = runtime JavaScript yang dibutuhkan yt-dlp untuk YouTube
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno

WORKDIR /app
COPY requirements.txt .

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates gcc libc6-dev \
 && pip install -r requirements.txt \
 && apt-get purge -y gcc libc6-dev \
 && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*

COPY . .

CMD ["sh", "start.sh"]
