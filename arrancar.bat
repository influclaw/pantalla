@echo off
cd /d "%~dp0"
py -3 -c "import segno,instaloader" 1>nul 2>nul
if errorlevel 1 py -3 -m pip install segno instaloader --quiet
start "Escaparate Detalls" /MIN py -3 escaparate\server.py
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:8080/panel
start "" http://127.0.0.1:8080/
