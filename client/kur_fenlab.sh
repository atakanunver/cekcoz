#!/bin/bash
# Farabi'de çalışır. Parola ortamdan: SSHPASS=... ./kur_fenlab.sh  (dosyaya yazılmaz)
set -e
cd "$(dirname "$0")"
H=ogretmen@${1:-192.168.23.16}  # kullanım: kur_fenlab.sh [tahta adresi]
S="sshpass -e ssh -o StrictHostKeyChecking=accept-new"
[ -d wheelhouse ] && ls wheelhouse/*.whl >/dev/null 2>&1 || uvx pip download --only-binary=:all: --python-version 3.11 \
  --platform manylinux_2_34_x86_64 --platform manylinux_2_28_x86_64 --platform manylinux2014_x86_64 \
  -d wheelhouse -r requirements.txt
$S $H 'mkdir -p ~/cekcoz-istemci ~/.config/autostart ~/.config/cekcoz ~/.cache/cekcoz'
sshpass -e scp -r *.py adim.lua requirements.txt wheelhouse $H:cekcoz-istemci/
$S $H 'cd ~/cekcoz-istemci && python3 -m venv .venv && .venv/bin/pip install -q --no-index --find-links wheelhouse -r requirements.txt'
sshpass -e scp cekcoz.desktop $H:.config/autostart/cekcoz.desktop
$S $H '~/cekcoz-istemci/.venv/bin/python -c "import PyQt6.QtWidgets, requests; print(\"import OK\")"'
# Betik adı komut metninde açık geçmesin: yoksa pgrep bu ssh kabuğunun kendisini bulur, başlatma atlanır.
$S $H 'B=tahta; pgrep -f "[c]ekcoz-istemci/tahta_buton" >/dev/null || (DISPLAY=:0 XAUTHORITY=$HOME/.Xauthority setsid nohup ~/cekcoz-istemci/.venv/bin/python ~/cekcoz-istemci/${B}_buton.py >/dev/null 2>&1 </dev/null & disown)'
sleep 4; $S $H 'pgrep -f "[c]ekcoz-istemci/tahta_buton" >/dev/null && echo "istemci çalışıyor" || echo "UYARI: istemci başlamadı"'
