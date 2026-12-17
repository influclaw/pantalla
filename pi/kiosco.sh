#!/bin/bash
# Abre la tele a pantalla completa cuando el programa ya responde.
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/escaparate-$(id -u).lock"
flock -n 9 || exit 0
until python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/show', timeout=2)" >/dev/null 2>&1; do
  sleep 1
done

if [ -n "${DISPLAY:-}" ] && command -v xset >/dev/null 2>&1; then
  xset s off || true
  xset -dpms || true
  xset s noblank || true
fi

CHROME=""
if command -v chromium >/dev/null 2>&1; then
  CHROME=chromium
elif command -v chromium-browser >/dev/null 2>&1; then
  CHROME=chromium-browser
else
  echo "Falta Chromium."
  exit 1
fi

exec "$CHROME" \
  --kiosk \
  --user-data-dir="$HOME/.config/escaparate-chromium" \
  --noerrdialogs \
  --no-first-run \
  --disable-features=CrashRecoveryBubble \
  --disable-infobars \
  --autoplay-policy=no-user-gesture-required \
  --check-for-update-interval=31536000 \
  --password-store=basic \
  http://127.0.0.1:8080/
