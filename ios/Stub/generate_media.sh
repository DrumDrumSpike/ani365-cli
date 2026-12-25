#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
MEDIA="$ROOT/media"
mkdir -p "$MEDIA"
ffmpeg -y -f lavfi -i "color=c=0x2f9e44:s=640x360:d=24:r=24" \
  -f lavfi -i "sine=frequency=440:sample_rate=44100:duration=24" \
  -i "$ROOT/episode.ass" \
  -map 0:v -map 1:a -map 2:0 \
  -c:v libx264 -pix_fmt yuv420p -tune stillimage -c:a aac -c:s copy \
  -metadata:s:s:0 language=rus -t 24 "$MEDIA/episode.mkv"
ffmpeg -y -i "$MEDIA/episode.mkv" -map 0:s:0 -c:s copy "$MEDIA/extracted.ass" >/dev/null
grep -q "Проверка субтитров ASS" "$MEDIA/extracted.ass"
ffmpeg -y -f lavfi -i "color=c=0xc45c26:s=300x450:d=1" -frames:v 1 "$MEDIA/poster.png"
echo "Wrote $MEDIA/episode.mkv and poster.png"
