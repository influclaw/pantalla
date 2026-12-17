#!/bin/bash
# Se ejecuta una vez dentro de la Raspberry Pi.
set -eu
cd "$(dirname "$0")/.."
DIR="$(pwd)"
USER_NAME="$(id -un)"
if [ "$(id -u)" -eq 0 ] || ! command -v raspi-config >/dev/null || [ ! -e /etc/init.d/lightdm ]; then
  echo "Ejecuta este instalador desde el usuario de la tienda en Raspberry Pi OS con escritorio, sin sudo."
  exit 1
fi

if [ ! -s "$DIR/data/rapidapi_key.txt" ] && [ -t 0 ]; then
  read -r -s -p "Clave RapidAPI (Intro para omitir): " rapid_key
  printf '\n'
  if [ -n "$rapid_key" ]; then
    mkdir -p "$DIR/data"
    (umask 077; printf '%s\n' "$rapid_key" > "$DIR/data/rapidapi_key.txt")
  fi
  unset rapid_key
fi

echo "Instalando el escaparate en $DIR"
sudo apt-get update
sudo apt-get install -y python3 python3-venv git network-manager
python3 -m venv "$DIR/.venv"
"$DIR/.venv/bin/python" -m pip install segno instaloader
if ! command -v chromium >/dev/null 2>&1 && ! command -v chromium-browser >/dev/null 2>&1; then
  sudo apt-get install -y chromium || sudo apt-get install -y chromium-browser
fi

sudo tee /etc/systemd/system/escaparate.service >/dev/null <<EOF
[Unit]
Description=Escaparate Detalls by Mara
After=network.target

[Service]
Type=simple
WorkingDirectory="$DIR"
ExecStart="$DIR/.venv/bin/python" "$DIR/escaparate/server.py"
Restart=always
RestartSec=2
User=$USER_NAME

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable escaparate.service
sudo systemctl restart escaparate.service

mkdir -p "$HOME/.config/autostart"
cat > "$HOME/.config/autostart/escaparate.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Escaparate Detalls by Mara
Exec="$DIR/pi/kiosco.sh"
X-GNOME-Autostart-enabled=true
EOF

if command -v labwc >/dev/null; then
  labwc_start="$HOME/.config/labwc/autostart"
  mkdir -p "$(dirname "$labwc_start")"
  if [ ! -e "$labwc_start" ] && [ -f /etc/xdg/labwc/autostart ]; then
    cp /etc/xdg/labwc/autostart "$labwc_start"
  fi
  launch=$(printf '%q & # escaparate-detalls' "$DIR/pi/kiosco.sh")
  if ! grep -Fq '# escaparate-detalls' "$labwc_start" 2>/dev/null; then
    printf '\n%s\n' "$launch" >> "$labwc_start"
  fi
fi

chmod +x "$DIR/pi/kiosco.sh" "$DIR/pi/instalar.sh"
sudo env SUDO_USER="$USER_NAME" raspi-config nonint do_boot_behaviour B4
sudo raspi-config nonint do_blanking 1
echo "Listo. Al encender la Raspberry se abre la tele sola."
