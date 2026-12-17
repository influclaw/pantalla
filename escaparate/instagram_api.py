"""Lectura de medios propios mediante Instagram Login de Meta."""
import json
import urllib.error
import urllib.parse
import urllib.request

HOST = 'https://graph.instagram.com'


def _request(url, token):
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise ValueError(f'Instagram rechazó la consulta (HTTP {exc.code}). Revisa el token y sus permisos.') from None
    except (OSError, ValueError):
        raise ValueError('No se pudo conectar con la API de Instagram.') from None


def posts(token, limit=12):
    fields = 'id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,children{id,media_type,media_url,thumbnail_url}'
    query = urllib.parse.urlencode({'fields': fields, 'limit': min(limit, 50)})
    url = HOST + '/me/media?' + query
    result = []
    seen = set()
    while url and len(result) < limit:
        if url in seen or len(seen) >= 20:
            break
        seen.add(url)
        payload = _request(url, token)
        if not isinstance(payload.get('data'), list):
            raise ValueError('La API no devolvió una lista de publicaciones.')
        result.extend(payload['data'][:limit - len(result)])
        paging = payload.get('paging') or {}
        url = paging.get('next') or ''
        # Solo se envía el token al dominio oficial.
        if url and (urllib.parse.urlsplit(url).scheme != 'https' or urllib.parse.urlsplit(url).hostname != 'graph.instagram.com'):
            raise ValueError('La API devolvió una dirección de paginación inesperada.')
    return result


def to_posts(entries):
    import redes
    result = []
    for entry in entries:
        permalink = str(entry.get('permalink') or '')
        code = redes.shortcode_from_url(permalink) or str(entry.get('id') or '')
        if not code:
            continue
        children = (entry.get('children') or {}).get('data') or [entry]
        for i, child in enumerate(children):
            video = child.get('media_type') == 'VIDEO'
            media = child.get('media_url') or child.get('thumbnail_url') or ''
            if not media:
                continue
            result.append({'shortcode': code if len(children) == 1 else f'{code}-{i+1}',
                'caption': entry.get('caption') or '', 'permalink': permalink,
                'taken': entry.get('timestamp') or '', 'is_video': video,
                'image_url': '' if video else media, 'video_url': media if video else ''})
    return result


def pull(token, folder):
    import redes
    entries = to_posts(posts(token))
    built = []
    for post in entries:
        try:
            filename, video = redes._save_media(post['video_url'] or post['image_url'], folder,
                post['shortcode'], 'https://www.instagram.com/')
        except OSError:
            continue
        if filename:
            built.append(redes._library_item('ig-', 'instagram', 'Instagram', '@detallsbymara', post, filename, video))
    return built, (f'Instagram al día · {len(built)} elementos' if built else 'Instagram no devolvió medios descargables.')
