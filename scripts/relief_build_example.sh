#!/usr/bin/env bash
# 重新產生入口睡魔的貼圖與深度資料，寫到 site/assets/models/（tour3d.js 與 demo 頁都讀那裡）。
# 用法：bash build.sh <暫存資料夾>   來源圖與除錯圖放在暫存資料夾，不進專案。
set -e
S="${1:?用法: build.sh <暫存資料夾>}"
D="$(cd "$(dirname "$0")" && pwd)"
OUT="$(cd "$D/../../../../assets/models" && pwd)"
mkdir -p "$S/work" "$S/dbg"
[ -f "$S/work/p028-2048.png" ] || ffmpeg -v error -y -i /d/video-agent/aomori-2026/source/phone-camera/IMG_20261109_104433.jpg -vf "scale=2048:1536:flags=lanczos" "$S/work/p028-2048.png"
"/c/Program Files/Blender Foundation/Blender 5.3/blender.exe" -b --factory-startup -P "$D/build_relief.py" -- "$(cygpath -w "$S/work/p028-2048.png")" "$(cygpath -w "$S/work")" "$(cygpath -w "$S/dbg")" 2>&1 | grep -E "RELIEF_OK|Error|Traceback|line " || true
for n in nebuta-body nebuta-sign; do ffmpeg -v error -y -i "$S/work/$n.png" -c:v libwebp -quality 84 -compression_level 6 "$OUT/$n.webp"; done
# 線稿縮到 62.5%（身體那張寬 1280）：舞台上最多約 1000 px 寬，夠用，檔案小一半以上。輪廓遮罩縮到 1/4。
for n in nebuta-body-line nebuta-sign-line; do ffmpeg -v error -y -i "$S/work/$n.png" -vf "scale=iw*0.625:-2:flags=lanczos" -c:v libwebp -quality 74 -compression_level 6 "$OUT/$n.webp"; done
for n in nebuta-body-mask nebuta-sign-mask; do ffmpeg -v error -y -i "$S/work/$n.png" -vf "scale=iw/4:-2:flags=bilinear" -c:v libwebp -quality 70 -compression_level 6 "$OUT/$n.webp"; done
ffmpeg -v error -y -i "$S/dbg/line.png" -vf scale=1800:-1 -q:v 3 "$S/dbg/line.jpg"
cp "$S/work/nebuta-relief.json" "$S/work/nebuta-relief.bin" "$OUT/"
ffmpeg -v error -y -i "$S/dbg/depth.png" -vf scale=1000:-1 -q:v 4 "$S/dbg/depth.jpg"
ffmpeg -v error -y -i "$S/dbg/cutout.png" -vf scale=1800:-1 -q:v 3 "$S/dbg/cutout.jpg"
ls -la "$OUT"
