#!/bin/sh
# Prepare a scene folder in the agent's sandbox: sh setup.sh <folder>
set -e
from=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$1" ~/bin
cd "$1"
# The sandbox has Chrome and FFmpeg, but its Node is too old for Hyperframes and it has no ffprobe.
pip install -q --user nodejs-wheel-binaries static-ffmpeg 2>/dev/null
packages=$(python3 -m site --user-site)
python3 -c "from static_ffmpeg import run; run.get_or_fetch_platform_executables_else_raise()" >/dev/null
# Hyperframes ignores tools stored inside the project, so these go in the home folder.
ln -sf "$packages/nodejs_wheel/bin/node" ~/bin/node
ln -sf "$packages/static_ffmpeg/bin/linux/ffprobe" ~/bin/ffprobe
echo '{"name":"scene","private":true}' > package.json
npm install "hyperframes@$(cat "$from/version.txt")" --no-audit --no-fund --loglevel=error
cp "$from/gsap.min.js" "$from/anek-latin.woff2" "$from/render.sh" .
[ -e index.html ] || cp "$from/starter.html" index.html
chmod +x render.sh
echo "ready: $PWD"
