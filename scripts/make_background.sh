#!/bin/sh
# Turns a short clip (the GIF Deej picked) into the page's moving background:
# blurred the way the portfolio blurs its photos, tinted red, looping without a jump.
#
#   scripts/make_background.sh path/to/clip.gif [red]
#
# red: 0 keeps the clip's own colors shifted toward red, 1 is all red. Default 0.5.
# Writes site/bg.mp4 and site/bg.jpg (the still shown before the video starts).
# Only the blurred version is kept in the repo and put online, never the sharp clip.
set -e

src="$1"
red="${2:-0.5}"
[ -f "$src" ] || { echo "usage: $0 clip.gif [red 0..1]"; exit 1; }
site="$(cd "$(dirname "$0")/.." && pwd)/site"

fade=0.6   # seconds: the end fades into the start, so the loop has no seam
dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$src")
offset=$(python3 -c "print(round($dur - 2 * $fade, 3))")

ffmpeg -v error -y -i "$src" -filter_complex "
  [0:v]fps=25,format=yuv444p,split[a][b];
  [a]trim=start=$fade,setpts=PTS-STARTPTS[body];
  [b]trim=end=$fade,setpts=PTS-STARTPTS[head];
  [body][head]xfade=transition=fade:duration=$fade:offset=$offset[loop];
  [loop]gblur=sigma=12,hue=h=-22:s=1.45,split[warm][x];
  [x]colorchannelmixer=rr=1.1:rg=.35:rb=.1:gr=.12:gg=.28:gb=.05:br=.1:bg=.18:bb=.2[allred];
  [warm][allred]blend=all_expr='A*(1-$red)+B*$red',format=yuv420p[v]" \
  -map "[v]" -an -c:v libx264 -crf 24 -preset slow -movflags +faststart "$site/bg.mp4"

ffmpeg -v error -y -i "$site/bg.mp4" -frames:v 1 -q:v 4 "$site/bg.jpg"
ls -l "$site/bg.mp4" "$site/bg.jpg"
