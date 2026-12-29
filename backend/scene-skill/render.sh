#!/bin/sh
# Render clip.mp4, deliver it, and take stills at the given seconds: ./render.sh 1 3 5 7
cd "$(dirname "$0")"
export PATH="$HOME/bin:$PATH" HYPERFRAMES_NO_TELEMETRY=1
rm -f still-*.png
./node_modules/.bin/hyperframes render . -o clip.mp4 --workers 1 --fps 24 > render.log 2>&1 || { tail -20 render.log; exit 1; }
mkdir -p /scratch/output && cp clip.mp4 index.html /scratch/output/
for t in "$@"; do ffmpeg -v error -y -ss "$t" -i clip.mp4 -frames:v 1 -vf scale=720:-2 "still-$t.png"; done
echo "delivered clip.mp4, $(ffprobe -v error -show_entries format=duration -of csv=p=0 clip.mp4) seconds. Stills: $(ls still-*.png 2>/dev/null | tr '\n' ' ')"
