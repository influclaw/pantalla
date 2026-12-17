#!/usr/bin/env python3
"""Descarga publicaciones públicas de Instagram y Facebook, sin contraseña.

Instagram y Facebook a veces cierran el listado. Se prueban varias vías
gratuitas y, si ninguna responde, se deja el motivo en el estado para
reintentarlo más tarde (en la tienda suele ir por otra red).
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
IG_APP = "936619743392459"
IG_USER = "detallsbymara"
FB_URL = "https://www.facebook.com/detallsbymara"


def human_ig_error(exc: BaseException) -> str:
    text = str(exc)
    if "429" in text or "Too Many" in text:
        return "Instagram ha bloqueado la descarga desde esta red. Lo reintento solo."
    if "login" in text.lower() or "LoginRequired" in text:
        return "Instagram no deja listar las publicaciones desde esta red. Lo reintento solo."
    if "403" in text:
        return "Instagram ha rechazado la consulta. Lo reintento solo."
    return "No he podido leer Instagram. Lo reintento solo."


def human_fb_error(exc: BaseException) -> str:
    text = str(exc)
    if "429" in text or "Too Many" in text:
        return "Facebook ha bloqueado la descarga desde esta red. Lo reintento solo."
    if "login" in text.lower():
        return "Facebook no deja leer las publicaciones del perfil desde esta red. Lo reintento solo."
    return "No he podido leer Facebook. Lo reintento solo."


def _get(url: str, headers=None, timeout: int = 25, data: bytes | None = None) -> tuple[int, bytes]:
    head = {"User-Agent": UA, "Accept-Language": "es"}
    if headers:
        head.update(headers)
    request = urllib.request.Request(url, data=data, headers=head)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, response.read()


def _strip_phone(text: str) -> str:
    text = re.sub(r"(?:\+?\d[\d\s().-]{6,}\d)", "", text or "")
    return re.sub(r"\s+", " ", text).strip()


def _caption_parts(caption: str) -> tuple[str, str]:
    caption = _strip_phone(caption or "")
    caption = re.sub(r"\s+", " ", caption).strip()
    if not caption:
        return "Publicación", ""
    title = caption.split(". ")[0].strip()
    if len(title) > 80:
        title = title[:80].rsplit(" ", 1)[0]
    return title or "Publicación", caption[:600]


def _when(stamp) -> str:
    try:
        moment = datetime.fromtimestamp(int(stamp), timezone.utc).astimezone()
        return moment.strftime("%d/%m/%Y")
    except (TypeError, ValueError, OSError):
        text = str(stamp or "").strip()
        return text[:40]


def _save_media(url: str, folder: Path, stem: str, referer: str) -> tuple[str, bool]:
    if not url or not url.startswith("http"):
        return "", False
    _status, data = _get(url, {"Referer": referer}, timeout=45)
    if len(data) < 800:
        return "", False
    if data[4:8] == b"ftyp":
        ext, video = ".mp4", True
    elif data.startswith(b"\x1aE\xdf\xa3"):
        ext, video = ".webm", True
    elif data.startswith(b"\xff\xd8"):
        ext, video = ".jpg", False
    elif data.startswith(b"\x89PNG"):
        ext, video = ".png", False
    elif len(data) > 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext, video = ".webp", False
    else:
        return "", False
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{stem}{ext}"
    temporary = target.with_suffix(target.suffix + ".part")
    temporary.write_bytes(data)
    os.replace(temporary, target)
    return target.name, video


def _node_to_post(node: dict) -> dict | None:
    if not isinstance(node, dict):
        return None
    shortcode = str(node.get("shortcode") or node.get("code") or "")
    if not shortcode:
        return None
    caption = ""
    edges = ((node.get("edge_media_to_caption") or {}).get("edges")) or []
    if edges and isinstance(edges[0], dict):
        caption = str((edges[0].get("node") or {}).get("text") or "")
    if not caption:
        caption = str(node.get("caption") or "")
        if isinstance(node.get("caption"), dict):
            caption = str(node["caption"].get("text") or "")
    image = str(node.get("display_url") or node.get("thumbnail_src") or node.get("display_uri") or "")
    video = str(node.get("video_url") or "")
    is_video = bool(node.get("is_video"))
    taken = node.get("taken_at_timestamp") or node.get("taken_at") or ""
    return {
        "shortcode": shortcode,
        "caption": caption,
        "image_url": image,
        "video_url": video,
        "is_video": is_video,
        "taken": taken,
        "permalink": f"https://www.instagram.com/p/{shortcode}/",
    }


def _via_instaloader(username: str) -> list:
    import instaloader

    loader = instaloader.Instaloader(
        download_pictures=False,
        download_videos=False,
        download_video_thumbnails=False,
        download_geotags=False,
        download_comments=False,
        save_metadata=False,
        quiet=True,
    )
    profile = instaloader.Profile.from_username(loader.context, username)
    posts = []
    for post in profile.get_posts():
        posts.append(
            {
                "shortcode": post.shortcode,
                "caption": post.caption or "",
                "image_url": post.url,
                "video_url": post.video_url if post.is_video else "",
                "is_video": bool(post.is_video),
                "taken": int(post.date_utc.timestamp()) if post.date_utc else "",
                "permalink": f"https://www.instagram.com/p/{post.shortcode}/",
            }
        )
        if len(posts) >= 12:
            break
    return posts


def _via_web_profile(username: str) -> list:
    url = "https://www.instagram.com/api/v1/users/web_profile_info/?username=" + urllib.parse.quote(username)
    _status, raw = _get(
        url,
        {
            "X-IG-App-ID": IG_APP,
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"https://www.instagram.com/{username}/",
            "Accept": "application/json",
        },
    )
    payload = json.loads(raw.decode("utf-8", "replace"))
    user = (payload.get("data") or {}).get("user") or {}
    edges = ((user.get("edge_owner_to_timeline_media") or {}).get("edges")) or []
    posts = []
    for edge in edges:
        post = _node_to_post((edge or {}).get("node") or {})
        if post:
            posts.append(post)
        if len(posts) >= 12:
            break
    return posts


def _shortcodes_from_html(html: str) -> list:
    found = []
    for code in re.findall(r'"shortcode":"([A-Za-z0-9_-]{5,})"', html or ""):
        if code not in found:
            found.append(code)
        if len(found) >= 12:
            break
    return found


def _via_profile_html(username: str) -> list:
    _status, raw = _get(f"https://www.instagram.com/{username}/", {"Accept": "text/html"})
    html = raw.decode("utf-8", "replace")
    if "login" in html[:500].lower() and "shortcode" not in html:
        raise RuntimeError("login")
    posts = []
    for code in _shortcodes_from_html(html):
        posts.append(
            {
                "shortcode": code,
                "caption": "",
                "image_url": "",
                "video_url": "",
                "is_video": False,
                "taken": "",
                "permalink": f"https://www.instagram.com/p/{code}/",
            }
        )
    return posts


def _embed_post(shortcode: str) -> dict:
    url = f"https://www.instagram.com/p/{shortcode}/embed/captioned/"
    _status, raw = _get(url, {"Accept": "text/html", "Referer": "https://www.instagram.com/"})
    html = raw.decode("utf-8", "replace")
    image = ""
    match = re.search(r'<img[^>]+class="[^"]*EmbeddedMediaImage[^"]*"[^>]+src="([^"]+)"', html)
    if not match:
        match = re.search(r'<img[^>]+src="(https://[^"]+)"', html)
    if match:
        image = html_unescape(match.group(1))
    caption = ""
    cap = re.search(r'class="Caption"[^>]*>([\s\S]*?)</div>', html)
    if cap:
        caption = re.sub(r"<[^>]+>", " ", cap.group(1))
        caption = html_unescape(caption)
    video = "/video" in html or "EmbeddedMediaVideo" in html
    return {
        "shortcode": shortcode,
        "caption": caption,
        "image_url": image,
        "video_url": "",
        "is_video": video,
        "taken": "",
        "permalink": f"https://www.instagram.com/p/{shortcode}/",
    }


def html_unescape(text: str) -> str:
    return (
        text.replace("&amp;", "&")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("\\u0026", "&")
        .replace("\\/", "/")
    )


def discover_instagram(username: str = IG_USER) -> list:
    errors = []
    for name, fn in (
        ("instaloader", _via_instaloader),
        ("perfil", _via_web_profile),
        ("html", _via_profile_html),
    ):
        try:
            posts = fn(username)
        except Exception as exc:
            errors.append(exc)
            continue
        if posts:
            filled = []
            for post in posts:
                if not post.get("image_url") and post.get("shortcode"):
                    try:
                        extra = _embed_post(post["shortcode"])
                        post["image_url"] = post.get("image_url") or extra.get("image_url") or ""
                        post["caption"] = post.get("caption") or extra.get("caption") or ""
                    except Exception:
                        pass
                filled.append(post)
            return filled
    if errors:
        raise errors[-1]
    return []


def _library_item(prefix: str, source: str, kicker: str, handle: str, post: dict, filename: str, video: bool) -> dict:
    title, text = _caption_parts(post.get("caption") or "")
    return {
        "id": prefix + post["shortcode"],
        "type": source,
        "enabled": True,
        "deleted": False,
        "source": source,
        "video": video,
        "image": f"/media/{source}/{filename}" if filename else "",
        "fit": "cover",
        "duration": 0,
        "template": "",
        "title": title,
        "text": text or "Publicación de la tienda.",
        "price": "",
        "kicker": kicker,
        "handle": handle,
        "when": _when(post.get("taken")),
        "qr_url": post.get("permalink") or "",
        "qr_title": "Escanea la publicación",
        "qr_hint": "Abre la publicación y síguenos en @detallsbymara.",
    }


def pull_instagram(folder: Path, username: str = IG_USER):
    try:
        posts = discover_instagram(username)
    except Exception as exc:
        return [], human_ig_error(exc)
    if not posts:
        return [], "Instagram no ha devuelto publicaciones. Lo reintento solo."
    built = []
    for post in posts:
        if not post.get("shortcode"):
            continue
        filename, video = "", False
        try:
            filename, video = _save_media(post.get("image_url") or "", folder, post["shortcode"], "https://www.instagram.com/")
        except Exception:
            filename = ""
        if not filename and post.get("video_url"):
            try:
                filename, video = _save_media(post["video_url"], folder, post["shortcode"], "https://www.instagram.com/")
            except Exception:
                filename = ""
        if not filename:
            continue
        built.append(_library_item("ig-", "instagram", "Instagram", "@detallsbymara", post, filename, video))
    if not built:
        return [], "He visto publicaciones de Instagram pero no he podido guardar las fotos."
    return built, f"Instagram al día · {len(built)} publicaciones"


def import_instagram(shortcode: str, folder: Path):
    shortcode = re.sub(r"[^A-Za-z0-9_-]", "", shortcode or "")
    if len(shortcode) < 5:
        return None, "El enlace no es una publicación de Instagram."
    try:
        post = _embed_post(shortcode)
    except Exception as exc:
        return None, human_ig_error(exc)
    if not post.get("image_url"):
        try:
            import instaloader

            loader = instaloader.Instaloader(quiet=True, download_pictures=False, download_videos=False, save_metadata=False)
            full = instaloader.Post.from_shortcode(loader.context, shortcode)
            post["image_url"] = full.url
            post["caption"] = full.caption or post.get("caption") or ""
            post["taken"] = int(full.date_utc.timestamp()) if full.date_utc else ""
            post["video_url"] = full.video_url if full.is_video else ""
            post["is_video"] = bool(full.is_video)
        except Exception as exc:
            if not post.get("image_url"):
                return None, human_ig_error(exc)
    filename, video = _save_media(post.get("image_url") or "", folder, shortcode, "https://www.instagram.com/")
    if not filename:
        return None, "No he podido guardar la foto de esa publicación."
    return _library_item("ig-", "instagram", "Instagram", "@detallsbymara", post, filename, video), "Publicación añadida"


def _facebook_posts_from_html(html: str) -> list:
    if not html or "login" in html[:800].lower() and "story_fbid" not in html and "/posts/" not in html:
        return []
    posts = []
    seen = set()
    for match in re.finditer(r'href="(https://(?:www\.|mbasic\.)?facebook\.com/[^"]+)"', html):
        href = html_unescape(match.group(1)).split("?")[0]
        if not re.search(r"/(posts|photos|videos|reel)/", href) and "story_fbid" not in href:
            continue
        if href in seen:
            continue
        seen.add(href)
        posts.append({"permalink": href, "caption": "", "image_url": "", "taken": ""})
        if len(posts) >= 8:
            break
    for match in re.finditer(r'"message"\s*:\s*\{\s*"text"\s*:\s*"((?:\\.|[^"\\])*)"', html):
        text = bytes(match.group(1), "utf-8").decode("unicode_escape", "replace")
        text = _strip_phone(text)
        if len(text) < 12:
            continue
        target = next((post for post in posts if not post["caption"]), None)
        if target:
            target["caption"] = text
    images = re.findall(r'https:\\?/\\?/scontent[^"\\]+\.(?:jpg|jpeg|png)', html)
    image_urls = []
    for image in images:
        url = html_unescape(image).replace("\\/", "/")
        if url not in image_urls:
            image_urls.append(url)
    for post, image in zip(posts, image_urls):
        post["image_url"] = image
    cleaned = []
    for index, post in enumerate(posts):
        if not post.get("caption") and not post.get("image_url"):
            continue
        post["shortcode"] = post.get("shortcode") or slug_from_url(post.get("permalink") or "", index)
        cleaned.append(post)
    return cleaned[:8]


def slug_from_url(url: str, index: int) -> str:
    tail = url.rstrip("/").split("/")[-1]
    tail = re.sub(r"[^A-Za-z0-9_-]", "", tail)[:40]
    return tail or f"fb-{index}"


def discover_facebook(page_url: str = FB_URL) -> list:
    errors = []
    username = page_url.rstrip("/").split("/")[-1] or "detallsbymara"
    urls = [
        f"https://mbasic.facebook.com/{username}",
        page_url,
    ]
    for url in urls:
        try:
            _status, raw = _get(url, {"Accept": "text/html"})
        except Exception as exc:
            errors.append(exc)
            continue
        posts = _facebook_posts_from_html(raw.decode("utf-8", "replace"))
        if posts:
            return posts
    if errors:
        raise errors[-1]
    return []


def pull_facebook(folder: Path, page_url: str = FB_URL):
    try:
        posts = discover_facebook(page_url)
    except Exception as exc:
        return [], human_fb_error(exc)
    if not posts:
        return [], "Facebook no ha dejado leer las publicaciones del perfil. Lo reintento solo."
    built = []
    for post in posts:
        filename, video = "", False
        if post.get("image_url"):
            try:
                filename, video = _save_media(post["image_url"], folder, post["shortcode"], "https://www.facebook.com/")
            except Exception:
                filename = ""
        if not filename and not post.get("caption"):
            continue
        if not filename:
            # Sin foto no entra en el pase, salvo que más adelante sea un anuncio.
            continue
        item_post = {
            "shortcode": post["shortcode"],
            "caption": post.get("caption") or "Publicación de Facebook",
            "taken": post.get("taken") or "",
            "permalink": post.get("permalink") or page_url,
        }
        built.append(_library_item("fb-", "facebook", "Facebook", "Detalls by Mara", item_post, filename, video))
    if not built:
        return [], "Facebook no ha dejado guardar las publicaciones. Lo reintento solo."
    return built, f"Facebook al día · {len(built)} publicaciones"


def shortcode_from_url(url: str) -> str:
    match = re.search(r"instagram\.com/(?:p|reel|tv)/([A-Za-z0-9_-]+)", url or "")
    return match.group(1) if match else ""
