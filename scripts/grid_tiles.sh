#!/usr/bin/env bash
# 把照片切成帶座標格線的放大圖，用來讀出輪廓點的座標（照片投影浮雕的「描輪廓」步驟）。
# 用法：
#   bash grid_tiles.sh <圖檔> <輸出資料夾>                         整張切成 2×2 四塊，放大 2 倍，每 50 px 一條線
#   bash grid_tiles.sh <圖檔> <輸出資料夾> X0 Y0 W H [倍數] [間距]   只出一塊細部（例如倍數 3、間距 25）
# 格線上的數字是原圖座標：黃色是 x（上緣與中間各一排），青色是 y（左緣與中間各一排）。
# 建議先把照片縮到寬 1800 左右再切：之後所有座標都用這張縮圖的座標，程式裡再乘比例換算。
set -e
[ -n "$2" ] || { echo "用法: grid_tiles.sh <圖檔> <輸出資料夾> [X0 Y0 W H [倍數] [間距]]"; exit 1; }
IMG="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
OUT="$2"; mkdir -p "$OUT"; cd "$OUT"
# drawtext 的字型路徑不能帶磁碟機的冒號，所以複製到輸出資料夾、用相對路徑
[ -f _font.ttf ] || cp /c/Windows/Fonts/arialbd.ttf _font.ttf

tile() { # X0 Y0 W H 倍數 間距 檔名
  local X0=$1 Y0=$2 W=$3 H=$4 K=$5 ST=$6 NAME=$7 G=$(( $6 * $5 ))
  local F="crop=$W:$H:$X0:$Y0,scale=$((W*K)):$((H*K)):flags=lanczos,drawgrid=w=$G:h=$G:t=1:c=yellow@0.55"
  local lab="fontfile=_font.ttf:fontsize=20:box=1:boxcolor=black@0.7"
  local midy=$(( (H / ST / 2) * G + 3 )) midx=$(( (W / ST / 2) * G + 3 ))
  for i in $(seq 0 $((W / ST))); do
    F="$F,drawtext=$lab:fontcolor=yellow:text='$((X0 + i*ST))':x=$((i*G + 3)):y=3"
    F="$F,drawtext=$lab:fontcolor=yellow:text='$((X0 + i*ST))':x=$((i*G + 3)):y=$midy"
  done
  for j in $(seq 1 $((H / ST))); do
    F="$F,drawtext=$lab:fontcolor=cyan:text='$((Y0 + j*ST))':x=3:y=$((j*G + 3))"
    F="$F,drawtext=$lab:fontcolor=cyan:text='$((Y0 + j*ST))':x=$midx:y=$((j*G + 3))"
  done
  ffmpeg -v error -y -i "$IMG" -vf "$F" -q:v 3 "$NAME"
  echo "$OUT/$NAME  (x $X0–$((X0+W)), y $Y0–$((Y0+H)))"
}

if [ -n "$6" ]; then
  tile "$3" "$4" "$5" "$6" "${7:-3}" "${8:-25}" "tile-$3-$4.jpg"
else
  IFS=, read -r IW IH < <(ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 "$IMG" | tr -d '\r')
  ST=50
  TW=$(( (IW / 2 + ST - 1) / ST * ST )); TH=$(( (IH / 2 + ST - 1) / ST * ST ))   # 每塊的寬高取到間距的整數倍
  for r in 0 1; do for c in 0 1; do
    X0=$(( c * TW )); Y0=$(( r * TH ))
    W=$(( IW - X0 < TW ? IW - X0 : TW )); H=$(( IH - Y0 < TH ? IH - Y0 : TH ))
    tile $X0 $Y0 $W $H 2 $ST "tile-r${r}c${c}.jpg"
  done; done
fi
