#!/usr/bin/env python3
"""Tele y panel de Detalls by Mara.

Sirve la pantalla, guarda lo que se cambia en el panel y trae las piezas
de la web. En la Raspberry arranca solo. En el ordenador se abre con arrancar.bat.
"""

from __future__ import annotations

import html
from html import unescape
import email.policy
from email.parser import BytesParser
import uuid
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import biblioteca
import redes
import instagram_api
import rapid_instagram
import repo_content

ROOT = Path(__file__).resolve().parent.parent
PREVIEW = ROOT / "preview"
DATA = ROOT / "data"
WEB_MEDIA = DATA / "media" / "web"
IG_MEDIA = DATA / "media" / "instagram"
FB_MEDIA = DATA / "media" / "facebook"
UPLOADS = DATA / "uploads"
CONFIG_PATH = DATA / "config.json"
PLAYLIST_PATH = DATA / "playlist.json"
STATUS_PATH = DATA / "status.json"
IG_TOKEN_PATH = DATA / "instagram_token.txt"
RAPID_KEY_PATH = DATA / "rapidapi_key.txt"
RAPID_STATE_PATH = DATA / "rapid_instagram_state.json"


def rapid_key() -> str:
    try:
        return RAPID_KEY_PATH.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return ""


def rapid_status() -> dict:
    try:
        info = rapid_instagram.budget(rapid_instagram.read_state(RAPID_STATE_PATH))
        return {"enabled": bool(rapid_key()), "remaining": info["remaining"],
                "last_at": info["last_at"], "next_at": info["next_at"]}
    except (OSError, ValueError, TypeError):
        return {"enabled": False, "error": "Revisa el registro de consultas de Instagram."}


def instagram_token() -> str:
    try:
        return IG_TOKEN_PATH.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return ""

HOST = "0.0.0.0"
PORT = 8080
SITE = "https://www.detallsbymara.com"
IG = "https://www.instagram.com/detallsbymara/"
FB = "https://www.facebook.com/detallsbymara"

LOCK = threading.Lock()
SYNC_LOCK = threading.Lock()
IG_LOCK = threading.Lock()
FB_LOCK = threading.Lock()
REPO_LOCK = threading.Lock()
REPO_WAKE = threading.Event()

DEFAULT_CONFIG = {
    "seconds": 20,
    "volume": 40,
    "promo_every": 4,
    "promo_enabled": True,
    "show_price": True,
    "repo_url": "",
    "repo_branch": "main",
    "wifi_ssid": "",
    "wifi_password": "",
    "instagram": IG,
    "facebook": FB,
    "website": SITE,
    "config_revision": 1,
}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")


def ensure_dirs() -> None:
    for folder in (DATA, WEB_MEDIA, IG_MEDIA, FB_MEDIA, UPLOADS):
        folder.mkdir(parents=True, exist_ok=True)


def read_json(path: Path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return fallback


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    saved = read_json(CONFIG_PATH, {})
    if isinstance(saved, dict):
        cfg.update(saved)
    return cfg


def save_config(cfg: dict) -> dict:
    cfg["config_revision"] = int(cfg.get("config_revision") or 0) + 1
    write_json(CONFIG_PATH, cfg)
    return cfg


def load_playlist() -> dict:
    data = read_json(PLAYLIST_PATH, {"revision": 0, "items": []})
    if not isinstance(data, dict):
        data = {"revision": 0, "items": []}
    data.setdefault("revision", 0)
    data.setdefault("items", [])
    data, dirty = biblioteca.migrate(data, load_config())
    if dirty:
        data["revision"] = int(data.get("revision") or 0) + 1
        write_json(PLAYLIST_PATH, data)
    return data


def save_playlist(data: dict) -> dict:
    data["revision"] = int(data.get("revision") or 0) + 1
    write_json(PLAYLIST_PATH, data)
    return data


def load_status() -> dict:
    status = read_json(STATUS_PATH, {})
    if not isinstance(status, dict):
        status = {}
    status.setdefault("syncing", False)
    status.setdefault("message", "Todavía no he mirado la web")
    status.setdefault("web_count", 0)
    status.setdefault("repo", "Sin repositorio")
    status.setdefault("instagram", "Todavía no he mirado Instagram")
    status.setdefault("facebook", "Todavía no he mirado Facebook")
    return status


def save_status(**kwargs) -> dict:
    with LOCK:
        status = load_status()
        status.update(kwargs)
        write_json(STATUS_PATH, status)
        return status


def plain_text(raw: str) -> str:
    html = unescape(unescape(raw or ""))
    html = html.replace("\\/", "/")
    html = re.sub(r"(?i)<br\s*/?>", " ", html)
    html = re.sub(r"(?i)</p>", " ", html)
    html = re.sub(r"<[^>]+>", " ", html)
    html = (
        html.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
    )
    html = re.sub(r"\s+", " ", html).strip()
    return html[:600]


def clamp_int(value, default: int, low: int, high: int) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        number = default
    return min(high, max(low, number))


def price_label(value) -> str:
    try:
        number = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return ""
    text = f"{number:.2f}".replace(".", ",")
    return f"{text} €"


def safe_name(name: str) -> str:
    name = Path(name).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "-", name)
    return cleaned.strip(".-") or "archivo"


def media_exists(url_path: str) -> bool:
    path = media_file(url_path)
    return path is not None and path.is_file() and path.stat().st_size > 0


def media_file(url_path: str):
    if not url_path or not url_path.startswith("/media/"):
        return None
    rel = url_path[len("/media/") :]
    folders = {
        "web": WEB_MEDIA,
        "uploads": UPLOADS,
        "instagram": IG_MEDIA,
        "facebook": FB_MEDIA,
    }
    if "/" in rel:
        folder, name = rel.split("/", 1)
        if folder in folders and name and "/" not in name:
            return folders[folder] / safe_name(name)
        return None
    return PREVIEW / "media" / safe_name(rel)


def promo_item() -> dict:
    return {
        "id": "promo-tienda",
        "enabled": True,
        "source": "web",
        "kind": "promo",
        "handle": "detallsbymara.com",
        "when": "Meliana · Valencia",
        "kicker": "La tienda y la web",
        "title": "Cada pieza, irrepetible",
        "text": "Casi todo está hecho enteramente a mano. Nunca existirán dos iguales. Pásate por Ausias March o compra en la web, con un 10% en la primera compra.",
        "price": "",
        "image": "/media/tienda.png",
        "fit": "cover",
        "video": False,
        "qr_url": SITE + "/",
        "qr_title": "Escanea la web",
        "qr_hint": "Entra en detallsbymara.com, mira las novedades y regístrate.",
    }


def visible_items(cfg: dict, playlist: dict) -> list:
    items = []
    for item in playlist.get("items", []):
        if not item.get("enabled", True):
            continue
        if item.get("kind") == "promo":
            continue
        if not media_exists(item.get("image", "")):
            continue
        shown = dict(item)
        if not cfg.get("show_price", True):
            shown["price"] = ""
        items.append(shown)
    promo_on = cfg.get("promo_enabled", True) and media_exists("/media/tienda.png")
    if not promo_on:
        return items
    every = int(cfg.get("promo_every") or 4)
    every = min(12, max(2, every))
    mixed = []
    if not items:
        return [promo_item()]
    for index, item in enumerate(items, start=1):
        mixed.append(item)
        if index % every == 0:
            mixed.append(promo_item())
    if mixed[-1].get("id") != "promo-tienda":
        mixed.append(promo_item())
    return mixed


def show_payload(reshuffle: bool = False) -> dict:
    with LOCK:
        cfg = load_config()
        playlist = load_playlist()
    slides, pass_n, _templates = biblioteca.resolve(playlist, cfg, media_exists, reshuffle=reshuffle)
    revision = f"{cfg.get('config_revision')}-{playlist.get('revision')}-{pass_n}-{len(slides)}"
    status = load_status() if cfg.get("repo_url") else {}
    return {
        "repo_checked_at": status.get("repo_checked_at"),
        "repo_ok": status.get("repo_ok"),
        "revision": revision,
        "seconds": int(cfg.get("seconds") or 20),
        "volume": int(cfg.get("volume") or 0),
        "pass": pass_n,
        "items": slides,
    }


def panel_payload() -> dict:
    with LOCK:
        cfg = load_config()
        playlist = load_playlist()
        status = load_status()
    slides, pass_n, templates = biblioteca.resolve(playlist, cfg, media_exists, reshuffle=False)
    rows = []
    for item in playlist.get("items", []):
        if not isinstance(item, dict):
            continue
        row = dict(item)
        for key in ("title", "text"):
            row[key] = unescape(unescape(str(row.get(key) or "")))
        row["ready"] = item.get("type") == "anuncio" or media_exists(item.get("image") or "")
        rows.append(row)
    public = dict(cfg)
    public["wifi_saved"] = bool(public.get("wifi_password"))
    public["wifi_password"] = ""
    public["instagram_connected"] = bool(instagram_token())
    return {
        "config": public,
        "rapid_instagram": rapid_status(),
        "items": rows,
        "status": status,
        "program": playlist.get("program") or {"revision": 1, "loop": []},
        "cycle": slides,
        "pass": pass_n,
        "templates": templates,
        "roles": biblioteca.ROLE_LABELS,
    }


def fetch(url: str, timeout: int = 40) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "DetallsByMara-Escaparate"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read()


def products_from_site() -> list:
    raw = fetch(SITE + "/").decode("utf-8", "replace")
    text = html.unescape(raw).replace("\\/", "/")
    decoder = json.JSONDecoder()
    found = []
    seen = set()
    cursor = 0
    while True:
        start = text.find('{"id":"', cursor)
        if start < 0:
            break
        try:
            obj, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            cursor = start + 6
            continue
        cursor = end
        if not isinstance(obj, dict):
            continue
        full = str(obj.get("fullUrl") or "")
        title = str(obj.get("title") or "").strip()
        if not full.startswith("/tienda/p/") or not title or full in seen:
            continue
        seen.add(full)
        image = obj.get("mainImage") or {}
        asset = str(image.get("assetUrl") or "")
        size = str(image.get("originalSize") or "")
        price = ""
        raw_price = obj.get("price") or {}
        if isinstance(raw_price, dict):
            price = price_label(raw_price.get("value"))
        found.append(
            {
                "title": title,
                "full": full,
                "text": plain_text(str(obj.get("description") or "")),
                "price": price,
                "asset": asset,
                "size": size,
            }
        )
    return found


def fit_for(size: str) -> str:
    match = re.match(r"(\d+)x(\d+)", size or "")
    if not match:
        return "cover"
    width, height = int(match.group(1)), int(match.group(2))
    if height > width * 1.15:
        return "portrait"
    return "cover"


def image_ext(data: bytes) -> str:
    if data.startswith(b"\xff\xd8"):
        return ".jpg"
    if data.startswith(b"\x89PNG"):
        return ".png"
    if len(data) > 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".jpg"


def stored_image(slug: str):
    for ext in (".jpg", ".png", ".webp"):
        candidate = WEB_MEDIA / f"{slug}{ext}"
        if candidate.is_file() and candidate.stat().st_size > 1000:
            return candidate
    return None


def download_image(url: str, slug: str) -> Path:
    WEB_MEDIA.mkdir(parents=True, exist_ok=True)
    data = fetch(url, timeout=60)
    real = WEB_MEDIA / f"{slug}{image_ext(data)}"
    tmp = real.with_suffix(real.suffix + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, real)
    return real


def sync_website() -> None:
    if not SYNC_LOCK.acquire(blocking=False):
        save_status(message="Ya estoy trayendo las piezas")
        return
    try:
        save_status(syncing=True, message="Leyendo la web de la tienda")
        products = products_from_site()
        if not products:
            save_status(syncing=False, message="La web no ha devuelto piezas. Se queda lo que ya había.")
            return
        total = len(products)
        ready = 0
        with LOCK:
            playlist = load_playlist()
        previous = {item["id"]: item for item in playlist.get("items", []) if item.get("id")}
        ordered = []
        for product in products:
            slug = safe_name(product["full"].rstrip("/").split("/")[-1])
            item_id = "web-" + slug
            existing = stored_image(slug)
            image_path = f"/media/web/{existing.name}" if existing else ""
            old = previous.get(item_id, {})
            item = {
                "id": item_id,
                "enabled": old.get("enabled", True),
                "deleted": False,
                "source": "web",
                "type": "tienda",
                "handle": "@detallsbymara",
                "when": "También en la web y en la tienda",
                "kicker": "Hecho a mano",
                "title": product["title"],
                "text": product["text"] or "Pieza hecha a mano en Meliana.",
                "price": product["price"],
                "image": image_path,
                "fit": old.get("fit") or fit_for(product["size"]),
                "video": False,
                "duration": old.get("duration", 0),
                "template": old.get("template", ""),
                "qr_url": SITE + product["full"],
                "qr_title": "Escanea y mira la pieza",
                "qr_hint": "Abre la pieza en la web. Síguenos en @detallsbymara.",
            }
            ordered.append(item)
            if product["asset"] and not existing:
                pictured = product["asset"] + ("&" if "?" in product["asset"] else "?") + "format=800w"
                try:
                    saved = download_image(pictured, slug)
                    item["image"] = f"/media/web/{saved.name}"
                except Exception:
                    item["image"] = old.get("image") or ""
            ready += 1
            if ready == 1 or ready % 5 == 0 or ready == total:
                with LOCK:
                    current = load_playlist()
                    biblioteca.upsert_items(current, ordered)
                    save_playlist(current)
                save_status(syncing=True, message=f"Guardando fotos {ready}/{total}", web_count=ready)
        with LOCK:
            current = load_playlist()
            biblioteca.merge_items(
                current,
                ordered,
                lambda item: item.get("source") == "web" or item.get("type") == "tienda",
            )
            save_playlist(current)
        save_status(syncing=False, message=f"Web al día · {total} piezas · {now_iso()}", web_count=total)
    except Exception as exc:
        save_status(syncing=False, message=f"No he podido leer la web: {exc}")
        traceback.print_exc()
    finally:
        SYNC_LOCK.release()


def sync_repo() -> None:
    if not REPO_LOCK.acquire(blocking=False):
        return
    try:
        cfg = load_config()
        raw_url = str(cfg.get("repo_url") or "").strip()
        branch = str(cfg.get("repo_branch") or "main").strip()
        if not raw_url:
            return
        url = repo_content.location(raw_url, branch)
        ref = f"refs/heads/{branch}"
        commit = repo_content.git("ls-remote", "--exit-code", "--refs", url, ref).split()[0]
        with LOCK:
            playlist = load_playlist()
            cached = playlist.get("repo_sync") or {}
            unchanged = (cached.get("url"), cached.get("branch"), cached.get("commit")) == (url, branch, commit)
            needs_program = cached.get("loop") and playlist["program"]["loop"] != cached["loop"]
            remote_items = cached.get("items")
            missing_media = remote_items is None or any(not media_exists(item.get("image")) for item in remote_items)
            if unchanged and not missing_media:
                # Normalize published entries with the same migration used on subsequent reads.
                normalized, _ = biblioteca.migrate({"items": remote_items}, cfg)
                remote_items = [item for item in normalized["items"] if item.get("source") == "repo"]
                local_items = [item for item in playlist["items"] if item.get("source") == "repo"]
                if needs_program or local_items != remote_items:
                    if needs_program:
                        playlist["program"]["loop"] = cached["loop"]
                        playlist["program"]["revision"] += 1
                    playlist["items"] = remote_items + [item for item in playlist["items"] if item.get("source") != "repo"]
                    save_playlist(playlist)
        if unchanged and not missing_media:
            save_status(repo="Repositorio al día", repo_checked_at=now_iso(), repo_ok=True, repo_commit=commit[:8])
            return

        with tempfile.TemporaryDirectory(prefix="contenido-", dir=DATA) as directory:
            checkout = Path(directory) / "checkout"
            repo_content.git("clone", "--depth", "1", "--single-branch", "--branch", branch, url, str(checkout))
            commit = repo_content.git("-C", str(checkout), "rev-parse", "HEAD")
            loop, paths = repo_content.read_content(checkout)
            built = repo_content.stage_media(checkout, UPLOADS, paths)
        with LOCK:
            current = load_config()
            if (current.get("repo_url"), current.get("repo_branch")) != (cfg.get("repo_url"), cfg.get("repo_branch")):
                return
            playlist = load_playlist()
            playlist["items"] = built + [item for item in playlist["items"] if item.get("source") != "repo"]
            if loop is not None and loop != playlist["program"]["loop"]:
                playlist["program"]["loop"] = loop
                playlist["program"]["revision"] += 1
            playlist["repo_sync"] = {"url": url, "branch": branch, "commit": commit, "loop": loop, "items": built}
            save_playlist(playlist)
        save_status(repo=f"Repositorio al día · {len(built)} archivos", repo_checked_at=now_iso(),
                    repo_ok=True, repo_commit=commit[:8])
    except (ValueError, IndexError, OSError, subprocess.SubprocessError) as exc:
        if isinstance(exc, json.JSONDecodeError):
            message = "playlist.json no se puede leer"
        elif isinstance(exc, ValueError):
            message = str(exc)
        elif isinstance(exc, FileNotFoundError):
            message = "No se encontró Git o un archivo del repositorio"
        else:
            message = "No pude leer la rama de GitHub. Comprueba el enlace y el acceso."
        save_status(repo=message[:200], repo_checked_at=now_iso(), repo_ok=False)
    finally:
        REPO_LOCK.release()


def repo_periodic() -> None:
    while True:
        REPO_WAKE.clear()
        started = time.monotonic()
        sync_repo()
        REPO_WAKE.wait(max(1, 300 - (time.monotonic() - started)))


def parse_form(body: bytes, content_type: str):
    if not content_type or not content_type.lower().startswith("multipart/form-data"):
        return {}, {}
    fields = {}
    files = {}
    message = BytesParser(policy=email.policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii", "replace") + b"\r\nMIME-Version: 1.0\r\n\r\n" + body)
    if not message.is_multipart():
        return fields, files
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        data = part.get_payload(decode=True) or b""
        filename = part.get_filename()
        if filename:
            files[name] = (filename, data)
        else:
            fields[name] = data.decode(part.get_content_charset() or "utf-8", "replace")
    return fields, files


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def send_bytes(self, data: bytes, content_type: str, status: int = 200, extra=None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for key, value in extra or []:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, obj, status: int = 200) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_bytes(data, "application/json; charset=utf-8", status)

    def send_file(self, path: Path, content_type: str) -> None:
        if not path.is_file():
            self.send_json({"error": "no está"}, 404)
            return
        data = path.read_bytes()
        self.send_bytes(data, content_type)

    def send_media(self, path: Path, content_type: str) -> None:
        size = path.stat().st_size
        start, end = 0, size - 1
        requested = self.headers.get("Range")
        if requested:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", requested.strip())
            if not match or not any(match.groups()) or not size:
                self.send_bytes(b"", content_type, 416, [("Content-Range", f"bytes */{size}")])
                return
            first, last = match.groups()
            if first:
                start = int(first)
                end = min(int(last), end) if last else end
            else:
                start = max(0, size - int(last))
            if start > end or start >= size:
                self.send_bytes(b"", content_type, 416, [("Content-Range", f"bytes */{size}")])
                return
        self.send_response(206 if requested else 200)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(max(0, end - start + 1)))
        if requested:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with path.open("rb") as stream:
                stream.seek(start)
                remaining = end - start + 1
                while remaining > 0:
                    chunk = stream.read(min(128 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 250_000_000:
            return b""
        return self.rfile.read(length) if length else b""

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        query = urllib.parse.parse_qs(parsed.query)
        if path in ("/", "/index.html"):
            self.send_file(PREVIEW / "index.html", "text/html; charset=utf-8")
            return
        if path in ("/panel", "/panel.html"):
            self.send_file(PREVIEW / "panel.html", "text/html; charset=utf-8")
            return
        if path == "/api/show":
            flag = (query.get("reshuffle") or ["0"])[0]
            self.send_json(show_payload(flag in ("1", "true")))
            return
        if path == "/api/panel":
            self.send_json(panel_payload())
            return
        if path == "/api/qr.svg":
            target = (query.get("u") or [SITE])[0]
            if not target.startswith("http"):
                target = SITE
            try:
                import io
                import segno

                buffer = io.BytesIO()
                segno.make(target, error="m").save(
                    buffer, kind="svg", scale=8, border=2, dark="#1c1612", light="#ffffff"
                )
                self.send_bytes(buffer.getvalue(), "image/svg+xml")
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)
            return
        if path.startswith("/media/"):
            file_path = media_file(path)
            if file_path is None or not file_path.is_file():
                self.send_json({"error": "no está"}, 404)
                return
            kind = "application/octet-stream"
            suffix = file_path.suffix.lower()
            kind = {
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".png": "image/png",
                ".gif": "image/gif",
                ".webp": "image/webp",
                ".svg": "image/svg+xml",
                ".mp4": "video/mp4",
                ".webm": "video/webm",
                ".mov": "video/mp4",
                ".m4v": "video/mp4",
            }.get(suffix, kind)
            self.send_media(file_path, kind)
            return
        self.send_json({"error": "no está"}, 404)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if int(self.headers.get("Content-Length") or 0) > 250_000_000:
            self.close_connection = True
            self.send_json({"error": "El archivo supera el límite de 250 MB."}, 413)
            return
        body = self.read_body()
        content_type = self.headers.get("Content-Type") or ""
        if path == "/api/config":
            try:
                incoming = json.loads(body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                self.send_json({"error": "json"}, 400)
                return
            if not isinstance(incoming, dict):
                self.send_json({"error": "json"}, 400)
                return
            if "repo_url" in incoming:
                url = str(incoming["repo_url"] or "").strip()
                if url and not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/?", url, re.ASCII):
                    self.send_json({"error": "Introduce la URL HTTPS del repositorio de GitHub sin credenciales."}, 400)
                    return
                incoming["repo_url"] = url
            with LOCK:
                cfg = load_config()
                for key in (
                    "seconds",
                    "volume",
                    "promo_every",
                    "promo_enabled",
                    "show_price",
                    "repo_url",
                    "repo_branch",
                    "wifi_ssid",
                    "wifi_password",
                ):
                    if key not in incoming:
                        continue
                    if key == "wifi_password" and incoming[key] == "" and cfg.get("wifi_password"):
                        continue
                    cfg[key] = incoming[key]
                cfg["seconds"] = clamp_int(cfg.get("seconds"), 20, 5, 180)
                cfg["volume"] = clamp_int(cfg.get("volume"), 40, 0, 100)
                cfg["promo_every"] = clamp_int(cfg.get("promo_every"), 4, 2, 12)
                save_config(cfg)
            if "repo_url" in incoming or "repo_branch" in incoming:
                save_status(repo="Pendiente de revisar" if cfg.get("repo_url") else "Sin repositorio",
                            repo_checked_at=None, repo_ok=None, repo_commit=None)
                REPO_WAKE.set()
            public = dict(cfg)
            public["wifi_saved"] = bool(public.get("wifi_password"))
            public["wifi_password"] = ""
            self.send_json({"ok": True, "config": public})
            return
        incoming = {}
        if "application/json" in content_type or path != "/api/upload":
            if body.strip():
                try:
                    incoming = json.loads(body.decode("utf-8") or "{}")
                except json.JSONDecodeError:
                    if path != "/api/upload":
                        self.send_json({"error": "json"}, 400)
                        return
                    incoming = {}
            if not isinstance(incoming, dict):
                self.send_json({"error": "json"}, 400)
                return
        if path == "/api/instagram/token":
            origin = urllib.parse.urlsplit(self.headers.get("Origin") or "")
            host = urllib.parse.urlsplit("//" + (self.headers.get("Host") or ""))
            if (self.client_address[0] not in ("127.0.0.1", "::1") or
                origin.hostname not in ("127.0.0.1", "localhost", "::1") or
                origin.netloc != host.netloc or "application/json" not in content_type):
                self.send_json({"error": "Configura Instagram desde el panel local."}, 403)
                return
            token = str(incoming.get("token") or "").strip()
            if not incoming.get("clear") and not re.fullmatch(r"[A-Za-z0-9._|:-]{20,4096}", token):
                self.send_json({"error": "El token no tiene un formato válido."}, 400)
                return
            with LOCK:
                if incoming.get("clear"):
                    IG_TOKEN_PATH.unlink(missing_ok=True)
                else:
                    DATA.mkdir(parents=True, exist_ok=True)
                    tmp = IG_TOKEN_PATH.with_suffix(".tmp")
                    tmp.write_text(token, encoding="utf-8")
                    try:
                        tmp.chmod(0o600)
                    except OSError:
                        pass
                    os.replace(tmp, IG_TOKEN_PATH)
            self.send_json({"ok": True})
            return
        if path == "/api/item":
            item_id = str(incoming.get("id") or "")
            with LOCK:
                playlist = load_playlist()
                found = False
                for item in playlist.get("items", []):
                    if item.get("id") != item_id:
                        continue
                    biblioteca.apply_edit(item, incoming)
                    found = True
                    break
                if item_id == "promo-tienda" and "enabled" in incoming:
                    cfg = load_config()
                    cfg["promo_enabled"] = bool(incoming["enabled"])
                    save_config(cfg)
                    for item in playlist.get("items", []):
                        if item.get("id") == "anuncio-web":
                            item["enabled"] = bool(incoming["enabled"])
                            found = True
                if found:
                    save_playlist(playlist)
            self.send_json({"ok": found})
            return
        if path == "/api/items":
            ids = [str(value) for value in incoming.get("ids") or [] if str(value)]
            with LOCK:
                playlist = load_playlist()
                chosen = [item for item in playlist.get("items", []) if item.get("id") in ids]
                if incoming.get("delete"):
                    for item in chosen:
                        delete_library_item(playlist, item)
                else:
                    for item in chosen:
                        patch = {}
                        for key in ("enabled", "duration", "template"):
                            if key in incoming:
                                patch[key] = incoming[key]
                        if patch:
                            biblioteca.apply_edit(item, patch)
                        if incoming.get("restore"):
                            biblioteca.apply_edit(item, {"restore": True})
                save_playlist(playlist)
            self.send_json({"ok": True, "count": len(chosen)})
            return
        if path == "/api/element":
            title = str(incoming.get("title") or "").strip()
            if not title:
                self.send_json({"error": "falta el título"}, 400)
                return
            stamp = datetime.now().strftime("%Y%m%d%H%M%S")
            item = {
                "id": "anuncio-" + stamp,
                "type": "anuncio",
                "enabled": True,
                "deleted": False,
                "source": "panel",
                "video": False,
                "image": "",
                "fit": "cover",
                "duration": biblioteca.clean_duration(incoming.get("duration")),
                "template": str(incoming.get("template") or "anuncio"),
                "title": title[:140],
                "text": str(incoming.get("text") or "")[:600],
                "price": str(incoming.get("price") or "")[:24],
                "kicker": str(incoming.get("kicker") or "En pantalla")[:48],
                "handle": "detallsbymara.com",
                "when": "Anuncio de la tienda",
                "qr_url": str(incoming.get("qr_url") or SITE + "/"),
                "qr_title": str(incoming.get("qr_title") or "Escanea la web")[:80],
                "qr_hint": str(incoming.get("qr_hint") or "Entra en detallsbymara.com.")[:180],
                "overrides": {},
                "remote": {},
            }
            with LOCK:
                playlist = load_playlist()
                playlist["items"].insert(0, item)
                save_playlist(playlist)
            self.send_json({"ok": True, "item": item})
            return
        if path == "/api/program":
            loop = biblioteca.clean_program(incoming)
            if not loop:
                self.send_json({"error": "el bucle está vacío"}, 400)
                return
            with LOCK:
                playlist = load_playlist()
                program = playlist.setdefault("program", {"revision": 1, "loop": []})
                program["loop"] = loop
                program["revision"] = int(program.get("revision") or 0) + 1
                save_playlist(playlist)
            self.send_json({"ok": True, "program": playlist["program"]})
            return
        if path == "/api/program/preview":
            loop = biblioteca.clean_program(incoming)
            with LOCK:
                playlist = load_playlist()
                cfg = load_config()
            playlist["program"] = {"loop": loop}
            key = biblioteca._selection_key(playlist, media_exists)
            picks = biblioteca._pick_ids(playlist, media_exists, 0, key)
            slides = biblioteca._expand(playlist, picks, cfg, media_exists)
            self.send_json({"items": slides, "seconds": sum(s["duration"] for s in slides)})
            return
        if path == "/api/template":
            with LOCK:
                playlist = load_playlist()
                if incoming.get("reset"):
                    reset_id = str(incoming.get("reset"))
                    playlist["templates"] = [
                        item for item in playlist.get("templates") or [] if item.get("id") != reset_id
                    ]
                elif incoming.get("duplicate"):
                    source_id = str(incoming.get("duplicate"))
                    source = next((item for item in biblioteca.templates_for(playlist.get("templates")) if item["id"] == source_id), None)
                    if not source:
                        self.send_json({"error": "no está"}, 404)
                        return
                    stamp = datetime.now().strftime("%H%M%S")
                    copy = {
                        "id": f"plantilla-{stamp}",
                        "name": (source.get("name") or "Plantilla") + " copia",
                        "builtin": False,
                        "regions": source.get("regions") or [],
                    }
                    playlist.setdefault("templates", []).append(biblioteca.clean_template(copy))
                else:
                    cleaned = biblioteca.clean_template(incoming)
                    if not cleaned["regions"]:
                        self.send_json({"error": "la plantilla no tiene piezas"}, 400)
                        return
                    playlist["templates"] = [
                        item for item in playlist.get("templates") or [] if item.get("id") != cleaned["id"]
                    ]
                    playlist["templates"].append(cleaned)
                save_playlist(playlist)
                templates = biblioteca.templates_for(playlist.get("templates"))
            self.send_json({"ok": True, "templates": templates})
            return
        if path == "/api/reshuffle":
            self.send_json(show_payload(True))
            return
        if path == "/api/import":
            url = str(incoming.get("url") or "").strip()
            code = redes.shortcode_from_url(url)
            if not code:
                self.send_json({"error": "Pega un enlace de una publicación de Instagram."}, 400)
                return
            item, message = redes.import_instagram(code, IG_MEDIA)
            if not item:
                self.send_json({"error": message}, 502)
                return
            with LOCK:
                playlist = load_playlist()
                biblioteca.upsert_items(playlist, [item])
                save_playlist(playlist)
            self.send_json({"ok": True, "message": message, "item": item})
            return
        if path == "/api/sync":
            if not body.strip():
                targets = {"web", "repo"}
            else:
                what = str(incoming.get("what") or "web")
                targets = {"web", "repo", "instagram", "facebook"} if what == "all" else {what}
            if "web" in targets:
                threading.Thread(target=sync_website, daemon=True).start()
            if "repo" in targets:
                threading.Thread(target=sync_repo, daemon=True).start()
            if "instagram" in targets:
                threading.Thread(target=sync_instagram, daemon=True).start()
            if "facebook" in targets:
                threading.Thread(target=sync_facebook, daemon=True).start()
            self.send_json({"ok": True})
            return
        if path == "/api/upload":
            fields, files = parse_form(body, content_type)
            upload = files.get("file")
            if not upload:
                self.send_json({"error": "falta el archivo"}, 400)
                return
            original, data = upload
            ext = Path(original).suffix.lower()
            if ext not in {".mp4", ".webm", ".mov", ".m4v", ".jpg", ".jpeg", ".png", ".webp"}:
                self.send_json({"error": "usa mp4, webm, jpg o png"}, 400)
                return
            if not data:
                self.send_json({"error": "el archivo está vacío"}, 400)
                return
            stamp = uuid.uuid4().hex[:12]
            stem = Path(original.replace("\\", "/")).stem[:80]
            filename = safe_name(f"{stamp}-{stem}") + ext
            UPLOADS.mkdir(parents=True, exist_ok=True)
            (UPLOADS / filename).write_bytes(data)
            video = ext in {".mp4", ".webm", ".mov", ".m4v"}
            title = (fields.get("title") or Path(original).stem).strip()[:140]
            text = (fields.get("text") or "").strip()[:600]
            if not text:
                text = "Vídeo de la tienda." if video else "Imagen de la tienda."
            qr_url = (fields.get("qr") or IG).strip() or IG
            item = {
                "id": "up-" + safe_name(Path(filename).stem),
                "enabled": True,
                "deleted": False,
                "source": "panel",
                "type": "video" if video else "imagen",
                "handle": "@detallsbymara",
                "when": "Añadido desde el panel",
                "kicker": "En la tienda",
                "title": title,
                "text": text,
                "price": (fields.get("price") or "").strip()[:24],
                "image": f"/media/uploads/{filename}",
                "fit": "cover",
                "video": video,
                "duration": biblioteca.clean_duration(fields.get("duration")),
                "template": (fields.get("template") or "").strip(),
                "qr_url": qr_url,
                "qr_title": "Escanea y síguenos",
                "qr_hint": "Abre Instagram, Facebook o la pieza en la web.",
                "overrides": {},
                "remote": {},
            }
            with LOCK:
                playlist = load_playlist()
                playlist["items"].insert(0, item)
                save_playlist(playlist)
            self.send_json({"ok": True, "item": item})
            return
        self.send_json({"error": "no está"}, 404)


def drop_upload(item: dict) -> None:
    path = media_file(item.get("image") or "")
    if path and path.is_file() and UPLOADS in path.parents:
        try:
            path.unlink()
        except OSError:
            pass


def delete_library_item(playlist: dict, item: dict) -> None:
    kind = item.get("type")
    if kind in ("video", "imagen") or (kind == "anuncio" and item.get("id") not in ("anuncio-web", "anuncio-redes")):
        drop_upload(item)
        playlist["items"] = [it for it in playlist.get("items", []) if it.get("id") != item.get("id")]
        return
    item["deleted"] = True
    item["enabled"] = False


def sync_instagram() -> None:
    if rapid_key():
        sync_rapid_instagram()
        return
    if not IG_LOCK.acquire(blocking=False):
        save_status(instagram="Ya estoy mirando Instagram")
        return
    try:
        save_status(syncing=True, instagram="Buscando publicaciones de Instagram")
        token = instagram_token()
        built, message = instagram_api.pull(token, IG_MEDIA) if token else redes.pull_instagram(IG_MEDIA)
        if not built:
            save_status(syncing=False, instagram=message)
            return
        with LOCK:
            playlist = load_playlist()
            biblioteca.upsert_items(playlist, built)
            save_playlist(playlist)
        save_status(syncing=False, instagram=message)
    except Exception as exc:
        save_status(syncing=False, instagram=str(exc) if isinstance(exc, ValueError) else redes.human_ig_error(exc))
    finally:
        IG_LOCK.release()


def save_rapid_items(payload):
    built, failed = rapid_instagram.import_payload(payload, IG_MEDIA)
    if built:
        with LOCK:
            playlist = load_playlist()
            biblioteca.upsert_items(playlist, built)
            save_playlist(playlist)
    return len(built), failed


def sync_rapid_instagram() -> None:
    if not IG_LOCK.acquire(blocking=False):
        return
    try:
        key = rapid_key()
        if not key or not rapid_instagram.reserve(RAPID_STATE_PATH):
            return
        save_status(instagram="Consultando vídeos de Instagram en RapidAPI")
        payload = rapid_instagram.fetch_feed(key)
        count, failed = save_rapid_items(payload)
        suffix = f" · {failed} descargas fallidas" if failed else ""
        save_status(instagram=f"Instagram · {count} vídeos disponibles{suffix} · {now_iso()}")
    except Exception as exc:
        message = str(exc) if isinstance(exc, ValueError) else "No se pudo completar la consulta de Instagram. Se esperará al próximo día."
        save_status(instagram=message)
    finally:
        IG_LOCK.release()


def sync_facebook() -> None:
    if not FB_LOCK.acquire(blocking=False):
        save_status(facebook="Ya estoy mirando Facebook")
        return
    try:
        save_status(syncing=True, facebook="Buscando publicaciones de Facebook")
        built, message = redes.pull_facebook(FB_MEDIA)
        if not built:
            save_status(syncing=False, facebook=message)
            return
        with LOCK:
            playlist = load_playlist()
            biblioteca.merge_items(playlist, built, lambda item: item.get("source") == "facebook")
            save_playlist(playlist)
        save_status(syncing=False, facebook=message)
    except Exception as exc:
        save_status(syncing=False, facebook=redes.human_fb_error(exc))
        traceback.print_exc()
    finally:
        FB_LOCK.release()


def social_later() -> None:
    while True:
        try:
            if rapid_key():
                sync_rapid_instagram()
        except Exception:
            traceback.print_exc()
        time.sleep(300)


def main() -> None:
    ensure_dirs()
    if not CONFIG_PATH.exists():
        write_json(CONFIG_PATH, dict(DEFAULT_CONFIG))
    if not PLAYLIST_PATH.exists():
        write_json(PLAYLIST_PATH, {"revision": 0, "items": []})
    if not STATUS_PATH.exists():
        write_json(STATUS_PATH, load_status())
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        print("Ya hay un escaparate abierto.")
        print(f"Tele:  http://127.0.0.1:{PORT}/")
        print(f"Panel: http://127.0.0.1:{PORT}/panel")
        return
    threading.Thread(target=sync_website, daemon=True).start()
    threading.Thread(target=repo_periodic, daemon=True).start()
    threading.Thread(target=social_later, daemon=True).start()
    print(f"Tele:  http://127.0.0.1:{PORT}/")
    print(f"Panel: http://127.0.0.1:{PORT}/panel")
    server.serve_forever()


if __name__ == "__main__":
    main()
