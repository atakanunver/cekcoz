#!/usr/bin/env bash
# Sistem paketlerini KURMAZ; eksikleri listeler, venv ve dizinleri hazırlar.
set -euo pipefail
APP_DIR=/opt/cekcoz
DATA_DIR=/var/lib/cekcoz
missing=()
command -v python3 >/dev/null || missing+=(python3)
command -v ffmpeg >/dev/null || missing+=(ffmpeg)
command -v dvisvgm >/dev/null || missing+=(dvisvgm)
for p in libcairo2-dev libpango1.0-dev texlive-latex-extra; do
  dpkg -s "$p" >/dev/null 2>&1 || missing+=("$p")
done
if ((${#missing[@]})); then
  echo "Eksik sistem paketleri: ${missing[*]}"
  echo "Kurulum: sudo apt install ${missing[*]}"
fi
command -v uv >/dev/null || { echo "uv bulunamadı"; exit 1; }
uv venv --python 3.12 "$APP_DIR/.venv"
uv pip install --python "$APP_DIR/.venv/bin/python" -r "$APP_DIR/requirements.txt"
mkdir -p "$DATA_DIR"/{data,outputs,temp,logs}
echo "Tamam. $APP_DIR/.env dosyasını .env.example'a göre doldurun (DB_PATH, OUTPUT_DIR, TEMP_DIR, LOG_DIR -> $DATA_DIR/...)."
((${#missing[@]})) && exit 2 || exit 0
