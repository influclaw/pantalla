#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
repo=https://github.com/influclaw/pantalla.git
branch=app
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT

GIT_TERMINAL_PROMPT=0 git clone --quiet --depth 1 --branch "$branch" -- "$repo" "$tmp/app"
files=(escaparate preview)
for folder in "${files[@]}"; do
  test -d "$tmp/app/$folder"
done
test -f "$tmp/app/escaparate/server.py"
test -f "$tmp/app/preview/panel.html"
test -f "$tmp/app/preview/index.html"
"$root/.venv/bin/python" -m compileall -q "$tmp/app/escaparate"

mkdir "$tmp/previous"
for folder in "${files[@]}"; do
  cp -a -- "$root/$folder" "$tmp/previous/"
done

healthy() {
  for _ in {1..15}; do
    if "$root/.venv/bin/python" -c 'import json, urllib.request; data=json.load(urllib.request.urlopen("http://127.0.0.1:8080/api/panel", timeout=2)); assert isinstance(data.get("items"), list)' 2>/dev/null; then
      return 0
    fi
    sleep 1
  done
  return 1
}

if cp -a -- "$tmp/app/escaparate" "$tmp/app/preview" "$root/" &&
   sudo systemctl restart escaparate.service && healthy; then
  git -C "$tmp/app" log -1 --format='Versión instalada %h'
else
  for folder in "${files[@]}"; do
    mv -- "$root/$folder" "$tmp/failed-$folder"
    mv -- "$tmp/previous/$folder" "$root/$folder"
  done
  sudo systemctl restart escaparate.service
  echo 'La actualización falló. Se ha restaurado la versión anterior.' >&2
  exit 1
fi
