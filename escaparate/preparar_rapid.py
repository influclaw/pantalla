"""Configura RapidAPI y, opcionalmente, importa una respuesta JSON ya obtenida."""
import getpass
import json
import os
import re
import sys
import time
from pathlib import Path

import server
import rapid_instagram


def main():
    payload = None
    if len(sys.argv) > 1:
        raw = Path(sys.argv[1]).read_text(encoding='utf-8-sig')
        payload = json.loads(raw[raw.index('{'):])
        rapid_instagram.recent_videos(payload)
    key = getpass.getpass('Clave RapidAPI: ').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{20,200}', key):
        raise SystemExit('Formato de clave no válido.')
    server.DATA.mkdir(parents=True, exist_ok=True)
    if not server.RAPID_STATE_PATH.exists():
        state = {'last_attempt': time.time() if payload else 0, 'attempts': []}
        rapid_instagram.write_state(server.RAPID_STATE_PATH, state)
    tmp = server.RAPID_KEY_PATH.with_suffix('.tmp')
    tmp.write_text(key, encoding='utf-8')
    try:
        tmp.chmod(0o600)
    except OSError:
        pass
    os.replace(tmp, server.RAPID_KEY_PATH)
    if payload:
        count, failed = server.save_rapid_items(payload)
        server.save_status(instagram=f'Instagram · {count} vídeos importados del JSON · {failed} descargas fallidas')
        print(f'Importados {count} vídeos; {failed} descargas fallidas. Sin consultas a RapidAPI.')
    with server.LOCK:
        playlist = server.load_playlist()
        program = playlist.setdefault('program', {'revision': 1, 'loop': []})
        loop = program.setdefault('loop', [])
        if not any(block.get('source') == 'instagram_video' for block in loop):
            block = next((b for b in loop if b.get('label', '').lower() == 'una publicación de instagram'
                          and b.get('source') == 'anuncio' and b.get('pick') != 'fijos'), None)
            if block is None:
                block = {'id': 'instagram-videos', 'label': 'Vídeo de Instagram al azar',
                         'duration': 0, 'template': '', 'element_ids': [], 'break_every': 0, 'break_ids': []}
                loop.append(block)
            block.update(source='instagram_video', pick='aleatorio', count=1)
            program['revision'] = int(program.get('revision') or 0) + 1
            server.save_playlist(playlist)
    print('Configuración guardada. Bloque de rotación preparado.')


if __name__ == '__main__':
    main()
