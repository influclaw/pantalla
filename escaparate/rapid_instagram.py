"""Sincronización diaria de vídeos de Instagram mediante RapidAPI."""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HOST = 'instagram-api-fast-reliable-data-scraper.p.rapidapi.com'
USER_ID = '29555364090'
USERNAME = 'detallsbymara'
DAY = 86400
WINDOW = 31 * DAY
LOCAL_BUDGET = 49
MAX_VIDEO_AGE = 30 * DAY


def read_state(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except FileNotFoundError:
        return {}


def write_state(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value), encoding='utf-8')
    os.replace(tmp, path)


def budget(state, now=None):
    now = time.time() if now is None else now
    attempts = [float(t) for t in state.get('attempts', []) if isinstance(t, (int, float)) and t > now - WINDOW]
    last = float(state.get('last_attempt') or 0)
    return {'remaining': max(0, LOCAL_BUDGET - len(attempts)),
            'next_at': max(last + DAY if last else 0, (min(attempts) + WINDOW) if len(attempts) >= LOCAL_BUDGET else 0),
            'last_at': last, 'attempts': attempts}


def reserve(path, now=None):
    now = time.time() if now is None else now
    state = read_state(path)
    info = budget(state, now)
    if now < info['next_at'] or not info['remaining']:
        return False
    state.update(last_attempt=now, attempts=info['attempts'] + [now])
    write_state(path, state)
    return True


def _cdn(url):
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or '').lower()
    return parsed.scheme == 'https' and any(host == d or host.endswith('.' + d) for d in ('cdninstagram.com', 'fbcdn.net'))


class CdnRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _cdn(newurl):
            raise ValueError('Redirección de vídeo no permitida')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_feed(key):
    url = 'https://' + HOST + '/reels?' + urllib.parse.urlencode({'include_feed_video': 'true', 'user_id': USER_ID})
    req = urllib.request.Request(url, headers={'X-RapidAPI-Key': key, 'X-RapidAPI-Host': HOST})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise ValueError(f'RapidAPI respondió HTTP {exc.code}. No se reintentará hoy.') from None


def recent_videos(payload, now=None):
    now = time.time() if now is None else now
    data = payload.get('data') or {}
    if payload.get('status') != 'ok' or not isinstance(data.get('items'), list):
        raise ValueError('RapidAPI no devolvió un listado válido.')
    result = []
    for row in data['items']:
        media = row.get('media') or {}
        user = media.get('user') or {}
        if str(user.get('username') or '').lower() != USERNAME:
            continue
        stamp = media.get('taken_at')
        code = str(media.get('code') or '')
        if media.get('media_type') != 2 or not isinstance(stamp, (int, float)) or not now - MAX_VIDEO_AGE <= stamp <= now + DAY:
            continue
        if not re.fullmatch(r'[A-Za-z0-9_-]{5,40}', code):
            continue
        versions = [v for v in media.get('video_versions') or [] if isinstance(v, dict) and _cdn(str(v.get('url') or ''))]
        if not versions:
            continue
        best = max(versions, key=lambda v: (v.get('width') or 0) * (v.get('height') or 0))
        caption = media.get('caption') or ''
        if isinstance(caption, dict):
            caption = caption.get('text') or ''
        result.append({'code': code, 'timestamp': stamp, 'url': best['url'], 'caption': str(caption)})
    return sorted(result, key=lambda v: v['timestamp'], reverse=True)


def download(video, folder):
    folder.mkdir(parents=True, exist_ok=True)
    filename = 'rapid-' + video['code'] + '.mp4'
    target = folder / filename
    if target.is_file() and target.stat().st_size > 1000:
        return filename
    if not _cdn(video['url']):
        raise ValueError('Dominio de vídeo no permitido')
    tmp = target.with_suffix('.part')
    req = urllib.request.Request(video['url'], headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.instagram.com/'})
    try:
        with urllib.request.build_opener(CdnRedirect).open(req, timeout=60) as response, tmp.open('wb') as out:
            total = 0
            while chunk := response.read(128 * 1024):
                total += len(chunk)
                if total > 150_000_000:
                    raise ValueError('Vídeo superior a 150 MB')
                out.write(chunk)
        with tmp.open('rb') as stream:
            header = stream.read(12)
        if total < 1000 or header[4:8] != b'ftyp':
            raise ValueError('La descarga no es un MP4 válido')
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return filename


def import_payload(payload, folder, now=None):
    import redes
    videos = recent_videos(payload, now)
    items, failed = [], 0
    for video in videos:
        try:
            filename = download(video, folder)
        except (OSError, ValueError):
            failed += 1
            continue
        code = video['code']
        post = {'shortcode': code, 'caption': video['caption'], 'taken': video['timestamp'],
                'permalink': 'https://www.instagram.com/reel/' + code + '/'}
        item = redes._library_item('ig-', 'instagram', 'Instagram', '@' + USERNAME, post, filename, True)
        if not video['caption']:
            item['title'] = 'Reel de Instagram · ' + datetime.fromtimestamp(video['timestamp'], timezone.utc).strftime('%d/%m/%Y')
        item['video'] = True
        item['published_at'] = video['timestamp']
        items.append(item)
    return items, failed
