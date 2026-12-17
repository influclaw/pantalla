#!/usr/bin/env python3
"""Biblioteca, bucle y plantillas del escaparate.

Los cambios que se hacen a mano viven en `overrides` y la siguiente
sincronización de la web o de las redes no los pisa.
"""

from __future__ import annotations

import hashlib
import html
import json
import random
import re
import threading

MODEL = 2
TYPES = ("tienda", "instagram", "facebook", "video", "imagen", "anuncio")
SOURCES = TYPES + ("instagram_video", "todos")
PICKS = ("orden", "aleatorio", "fijos", "recientes")
ROLES = ("media", "brand", "handle", "kicker", "title", "price", "text", "qr", "footer", "custom", "social_web", "social_instagram", "social_facebook")
REMOTE_KEYS = (
    "title",
    "text",
    "price",
    "kicker",
    "handle",
    "when",
    "qr_url",
    "qr_title",
    "qr_hint",
    "image",
    "video",
    "fit",
)
CONTENT_KEYS = (
    "title",
    "text",
    "price",
    "kicker",
    "handle",
    "when",
    "qr_url",
    "qr_title",
    "qr_hint",
    "fit",
)
LIMITS = {
    "title": 140,
    "text": 600,
    "price": 24,
    "kicker": 48,
    "handle": 48,
    "when": 80,
    "qr_url": 300,
    "qr_title": 80,
    "qr_hint": 180,
    "fit": 16,
}
ROLE_LABELS = {
    "media": "Foto o vídeo",
    "brand": "Marca",
    "handle": "Usuario",
    "kicker": "Antetítulo",
    "title": "Título",
    "price": "Precio",
    "text": "Texto",
    "qr": "Código QR",
    "footer": "Pie",
    "custom": "Texto libre",
    "social_web": "Web y QR",
    "social_instagram": "Instagram y QR",
    "social_facebook": "Facebook y QR",
}

_cycle_lock = threading.Lock()
_cycle = {"key": "", "pass": 0, "picks": []}


def slug(value, fallback: str = "id") -> str:
    text = re.sub(r"[^A-Za-z0-9_-]", "-", str(value or ""))
    text = text.strip("-")[:48]
    return text or fallback


def clamp_int(value, default: int, low: int, high: int) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        number = default
    return min(high, max(low, number))


def clean_duration(value, default: int = 0) -> int:
    number = clamp_int(value, default, 0, 180)
    if 0 < number < 3:
        return 3
    return number


def region(role: str, x, y, w, h, **extra) -> dict:
    item = {"id": role, "role": role, "x": x, "y": y, "w": w, "h": h}
    item.update(extra)
    return item


def _builtin_templates() -> list:
    mitad = [
        region("media", 0, 0, 62, 100),
        region("brand", 64.2, 3.2, 33, 8),
        region("handle", 64.2, 12.4, 33, 8),
        region("kicker", 64.2, 22.2, 33, 4.2),
        region("title", 64.2, 27, 33, 13),
        region("price", 64.2, 41.2, 18, 5),
        region("text", 64.2, 47.2, 33, 16),
        region("qr", 64.2, 65, 33, 25),
        region("footer", 64.2, 92, 33, 6),
    ]
    ficha = [
        region("media", 0, 0, 46, 100),
        region("brand", 49, 4, 47, 8),
        region("handle", 49, 13, 47, 7),
        region("kicker", 49, 22, 47, 4),
        region("title", 49, 27, 47, 14),
        region("price", 49, 42, 20, 5),
        region("text", 49, 48, 47, 22),
        region("qr", 49, 72, 47, 18),
        region("footer", 49, 92, 47, 6),
    ]
    completa = [
        region("media", 0, 0, 100, 100, scrim="bottom"),
        region("brand", 4, 6, 34, 8, tone="light"),
        region("kicker", 4, 64, 58, 4, tone="light"),
        region("title", 4, 69, 58, 12, tone="light"),
        region("price", 4, 82, 18, 5, tone="light"),
        region("text", 4, 88, 56, 8, tone="light"),
        region("qr", 74, 64, 22, 30, tone="light"),
        region("footer", 4, 3, 50, 4, tone="light"),
    ]
    anuncio = [
        region("media", 0, 0, 100, 100, scrim="full"),
        region("kicker", 10, 18, 80, 6, tone="light", align="center"),
        region("title", 8, 26, 84, 18, tone="light", align="center"),
        region("text", 12, 46, 76, 14, tone="light", align="center"),
        region("qr", 34, 64, 32, 26, tone="light", align="center"),
        region("footer", 10, 92, 80, 5, tone="light", align="center"),
    ]
    redes = [
        region("brand", 5, 4, 35, 9),
        region("title", 5, 15, 90, 15),
        region("social_web", 5, 35, 28, 54),
        region("social_instagram", 36, 35, 28, 54),
        region("social_facebook", 67, 35, 28, 54),
        region("footer", 5, 93, 90, 5),
    ]
    specs = [
        ("mitad", "Mitad y mitad", mitad),
        ("completa", "Pantalla completa", completa),
        ("ficha", "Ficha", ficha),
        ("anuncio", "Anuncio", anuncio),
        ("redes", "Síguenos en redes", redes),
        ("propia", "La mía", [dict(part) for part in mitad]),
    ]
    return [
        {"id": key, "name": name, "builtin": True, "regions": parts}
        for key, name, parts in specs
    ]


def web_anuncio() -> dict:
    return {
        "id": "anuncio-web",
        "type": "anuncio",
        "enabled": True,
        "deleted": False,
        "source": "panel",
        "video": False,
        "image": "/media/tienda.png",
        "fit": "cover",
        "duration": 0,
        "template": "anuncio",
        "title": "Cada pieza, irrepetible",
        "text": "Casi todo está hecho enteramente a mano. Nunca existirán dos iguales. Pásate por Ausias March o compra en la web, con un 10% en la primera compra.",
        "price": "",
        "kicker": "La tienda y la web",
        "handle": "detallsbymara.com",
        "when": "Meliana · Valencia",
        "qr_url": "https://www.detallsbymara.com/",
        "qr_title": "Escanea la web",
        "qr_hint": "Entra en detallsbymara.com, mira las novedades y regístrate.",
        "overrides": {},
        "remote": {},
    }


def redes_anuncio() -> dict:
    item = web_anuncio()
    item.update(id="anuncio-redes", title="Síguenos en nuestras redes", text="", template="redes")
    return item


def default_loop(every: int = 4, promo_on: bool = True) -> list:
    return [
        {
            "id": "bloque-tienda",
            "label": "Piezas de la tienda",
            "source": "tienda",
            "pick": "orden",
            "count": 0,
            "duration": 0,
            "template": "",
            "element_ids": [],
            "break_every": every if promo_on else 0,
            "break_ids": ["anuncio-web"] if promo_on else [],
        }
    ]


def guess_type(item: dict) -> str:
    current = item.get("type")
    if current in TYPES:
        return current
    if item.get("kind") == "promo":
        return "anuncio"
    source = item.get("source")
    if source == "web":
        return "tienda"
    if source in ("instagram", "facebook"):
        return source
    if item.get("video"):
        return "video"
    if source in ("panel", "repo"):
        return "imagen"
    return "tienda"


def migrate(data: dict, cfg: dict | None = None):
    dirty = False
    if not isinstance(data, dict):
        data = {"revision": 0, "items": []}
        dirty = True
    items = data.get("items")
    if not isinstance(items, list):
        items = []
        data["items"] = items
        dirty = True
    kept = []
    for item in items:
        if not isinstance(item, dict) or not item.get("id"):
            dirty = True
            continue
        kind = guess_type(item)
        if item.get("type") != kind:
            item["type"] = kind
            dirty = True
        if not isinstance(item.get("overrides"), dict):
            item["overrides"] = {}
            dirty = True
        if "duration" not in item:
            item["duration"] = 0
            dirty = True
        if "template" not in item:
            item["template"] = "anuncio" if kind == "anuncio" else ""
            dirty = True
        if "deleted" not in item:
            item["deleted"] = False
            dirty = True
        if "remote" not in item or not isinstance(item.get("remote"), dict):
            item["remote"] = {}
            dirty = True
        if "kind" in item:
            item.pop("kind", None)
            dirty = True
        kept.append(item)
    if len(kept) != len(items):
        data["items"] = kept
        dirty = True
    if not any(item.get("id") == "anuncio-web" for item in data["items"]):
        data["items"].append(web_anuncio())
        dirty = True
    if not any(item.get("id") == "anuncio-redes" for item in data["items"]):
        data["items"].append(redes_anuncio())
        dirty = True
    program = data.get("program")
    if not isinstance(program, dict) or not isinstance(program.get("loop"), list) or not program.get("loop"):
        every = 4
        promo_on = True
        if isinstance(cfg, dict):
            every = clamp_int(cfg.get("promo_every"), 4, 2, 12)
            promo_on = bool(cfg.get("promo_enabled", True))
        data["program"] = {"revision": 1, "loop": default_loop(every, promo_on)}
        dirty = True
    if not isinstance(data.get("templates"), list):
        data["templates"] = []
        dirty = True
    if data.get("model") != MODEL:
        data["model"] = MODEL
        dirty = True
    return data, dirty


def clean_region(raw, index: int):
    if not isinstance(raw, dict):
        return None
    role = str(raw.get("role") or "")
    if role not in ROLES:
        return None

    def num(value, default, low, high):
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = default
        return max(low, min(high, number))

    width = num(raw.get("w"), 20, 6, 100)
    height = num(raw.get("h"), 10, 4, 100)
    x = num(raw.get("x"), 0, 0, 96)
    y = num(raw.get("y"), 0, 0, 96)
    if x + width > 100:
        width = 100 - x
    if y + height > 100:
        height = 100 - y
    region_id = slug(raw.get("id") or f"{role}-{index}", f"{role}-{index}")
    cleaned = {
        "id": region_id,
        "role": role,
        "x": round(x, 2),
        "y": round(y, 2),
        "w": round(max(6, width), 2),
        "h": round(max(4, height), 2),
    }
    if role == "custom":
        cleaned["value"] = str(raw.get("value") or "")[:300]
    if raw.get("tone") == "light":
        cleaned["tone"] = "light"
    if raw.get("align") == "center":
        cleaned["align"] = "center"
    if raw.get("scrim") in ("bottom", "full"):
        cleaned["scrim"] = raw["scrim"]
    return cleaned


def clean_template(raw: dict, fallback_id: str = "plantilla") -> dict:
    if not isinstance(raw, dict):
        raw = {}
    regions = []
    seen = set()
    for index, part in enumerate(raw.get("regions") or []):
        cleaned = clean_region(part, index)
        if not cleaned:
            continue
        base = cleaned["id"]
        number = 2
        while cleaned["id"] in seen:
            cleaned["id"] = f"{base}-{number}"
            number += 1
        seen.add(cleaned["id"])
        regions.append(cleaned)
    return {
        "id": slug(raw.get("id") or fallback_id, fallback_id),
        "name": str(raw.get("name") or "Plantilla")[:40],
        "builtin": bool(raw.get("builtin")),
        "regions": regions,
    }


def templates_for(saved) -> list:
    overrides = {}
    if isinstance(saved, list):
        for item in saved:
            if isinstance(item, dict) and item.get("id"):
                overrides[item["id"]] = item
    result = []
    known = set()
    for spec in _builtin_templates():
        known.add(spec["id"])
        if spec["id"] in overrides:
            merged = clean_template(overrides[spec["id"]], spec["id"])
            merged["id"] = spec["id"]
            merged["builtin"] = True
            if not merged["name"]:
                merged["name"] = spec["name"]
            if not merged["regions"]:
                merged["regions"] = spec["regions"]
            result.append(merged)
        else:
            result.append(spec)
    for key, spec in overrides.items():
        if key in known:
            continue
        cleaned = clean_template(spec, key)
        cleaned["builtin"] = False
        result.append(cleaned)
    return result


def clean_block(raw, index: int) -> dict:
    if not isinstance(raw, dict):
        raw = {}
    source = str(raw.get("source") or "tienda")
    if source not in SOURCES:
        source = "tienda"
    pick = str(raw.get("pick") or "orden")
    if pick not in PICKS:
        pick = "orden"
    element_ids = []
    for value in raw.get("element_ids") or []:
        text = str(value).strip()
        if text and text not in element_ids:
            element_ids.append(text[:80])
        if len(element_ids) >= 500:
            break
    break_ids = []
    for value in raw.get("break_ids") or []:
        text = str(value).strip()
        if text and text not in break_ids:
            break_ids.append(text[:80])
        if len(break_ids) >= 6:
            break
    return {
        "id": slug(raw.get("id") or f"bloque-{index + 1}", f"bloque-{index + 1}"),
        "label": str(raw.get("label") or "Bloque")[:80],
        "source": source,
        "pick": pick,
        "count": clamp_int(raw.get("count"), 0, 0, 500),
        "duration": clean_duration(raw.get("duration")),
        "template": slug(raw.get("template") or "", "") if raw.get("template") else "",
        "element_ids": element_ids,
        "break_every": clamp_int(raw.get("break_every"), 0, 0, 30),
        "break_ids": break_ids,
    }


def clean_program(raw) -> list:
    entries = raw.get("loop") if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        entries = []
    loop = []
    seen = set()
    for index, block in enumerate(entries[:100]):
        cleaned = clean_block(block, index)
        base = cleaned["id"]
        number = 2
        while cleaned["id"] in seen:
            cleaned["id"] = f"{base}-{number}"[:48]
            number += 1
        seen.add(cleaned["id"])
        loop.append(cleaned)
    return loop


def remote_of(item: dict) -> dict:
    return {key: item.get(key, "") for key in ("title", "text", "price", "kicker", "handle", "when", "qr_url")}


def _touch_existing(old: dict, inc: dict) -> None:
    overrides = old.get("overrides") if isinstance(old.get("overrides"), dict) else {}
    old["overrides"] = overrides
    for key in REMOTE_KEYS:
        if key in overrides or key not in inc:
            continue
        if key == "image" and not inc.get(key):
            continue
        old[key] = inc[key]
    if inc.get("type") in TYPES:
        old["type"] = inc["type"]
    if inc.get("source"):
        old["source"] = inc["source"]
    if inc.get("published_at"):
        old["published_at"] = inc["published_at"]
    old["remote"] = remote_of(inc)
    old.setdefault("duration", 0)
    old.setdefault("template", "")
    old.setdefault("enabled", True)
    old["deleted"] = False


def _fresh(inc: dict) -> dict:
    item = dict(inc)
    item.setdefault("overrides", {})
    item.setdefault("duration", 0)
    item.setdefault("template", "")
    item.setdefault("enabled", True)
    item.setdefault("deleted", False)
    item.setdefault("video", False)
    item.setdefault("fit", "cover")
    item.setdefault("image", "")
    item["remote"] = remote_of(inc)
    return item


def upsert_items(playlist: dict, incoming: list) -> None:
    items = playlist.setdefault("items", [])
    index = {item.get("id"): pos for pos, item in enumerate(items) if isinstance(item, dict)}
    for inc in incoming:
        if not isinstance(inc, dict) or not inc.get("id"):
            continue
        pos = index.get(inc["id"])
        if pos is None:
            items.append(_fresh(inc))
            index[inc["id"]] = len(items) - 1
            continue
        old = items[pos]
        if old.get("deleted"):
            continue
        _touch_existing(old, inc)


def merge_items(playlist: dict, incoming: list, match) -> None:
    items = [item for item in playlist.get("items") or [] if isinstance(item, dict)]
    by_id = {item["id"]: item for item in items if item.get("id")}
    incoming_ids = []
    for inc in incoming:
        if not isinstance(inc, dict) or not inc.get("id"):
            continue
        incoming_ids.append(inc["id"])
        old = by_id.get(inc["id"])
        if old and old.get("deleted"):
            continue
        if old:
            _touch_existing(old, inc)
        else:
            by_id[inc["id"]] = _fresh(inc)
    merged = []
    seen = set()
    for item_id in incoming_ids:
        if item_id in seen or item_id not in by_id:
            continue
        seen.add(item_id)
        merged.append(by_id[item_id])
    for old in items:
        item_id = old.get("id")
        if not item_id or item_id in seen:
            continue
        if match(old):
            if old.get("deleted") or old.get("overrides"):
                merged.append(old)
                seen.add(item_id)
        else:
            merged.append(old)
            seen.add(item_id)
    playlist["items"] = merged


def apply_edit(item: dict, incoming: dict) -> dict:
    overrides = item.get("overrides") if isinstance(item.get("overrides"), dict) else {}
    item["overrides"] = overrides
    for key in CONTENT_KEYS:
        if key not in incoming:
            continue
        value = str(incoming.get(key) or "")[: LIMITS[key]]
        if key == "fit" and value not in ("cover", "portrait"):
            value = "cover"
        item[key] = value
        overrides[key] = value
    if "duration" in incoming:
        item["duration"] = clean_duration(incoming.get("duration"))
    if "template" in incoming:
        item["template"] = slug(incoming.get("template") or "", "") if incoming.get("template") else ""
    if "enabled" in incoming:
        item["enabled"] = bool(incoming.get("enabled"))
    reset = incoming.get("reset")
    remote = item.get("remote") if isinstance(item.get("remote"), dict) else {}
    if isinstance(reset, list):
        for key in reset:
            if key not in CONTENT_KEYS:
                continue
            overrides.pop(key, None)
            if key in remote:
                item[key] = remote[key]
    if incoming.get("restore"):
        item["deleted"] = False
        item["enabled"] = True
    return item


def eligible(item: dict, media_ok) -> bool:
    if not isinstance(item, dict) or not item.get("id"):
        return False
    if item.get("deleted") or not item.get("enabled", True):
        return False
    if item.get("type") == "anuncio":
        return True
    return bool(media_ok(item.get("image") or ""))


def _selection_key(playlist: dict, media_ok) -> str:
    ids = [item["id"] for item in playlist.get("items") or [] if eligible(item, media_ok)]
    blob = json.dumps({"loop": playlist.get("program", {}).get("loop") or [], "ids": ids}, ensure_ascii=False)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


def _pick_ids(playlist: dict, media_ok, pass_n: int, key: str, previous=()) -> list:
    rng = random.Random(int(hashlib.sha1(f"{key}:{pass_n}".encode("utf-8")).hexdigest()[:8], 16))
    items = [item for item in playlist.get("items") or [] if isinstance(item, dict)]
    by_id = {item["id"]: item for item in items if item.get("id")}
    picks = []
    for block_index, block in enumerate(playlist.get("program", {}).get("loop") or []):
        source = block.get("source")
        pool = []
        for item in items:
            if not eligible(item, media_ok):
                continue
            if source == "instagram_video" and not (item.get("type") == "instagram" and item.get("video")):
                continue
            if source not in ("todos", "instagram_video") and item.get("type") != source:
                continue
            pool.append(item)
        pick = block.get("pick")
        if pick == "fijos":
            chosen = []
            for item_id in block.get("element_ids") or []:
                item = by_id.get(item_id)
                if item and eligible(item, media_ok):
                    chosen.append(item["id"])
            if block.get("count"):
                chosen = chosen[: block["count"]]
        elif pick == "recientes":
            pool.sort(key=lambda item: int(item.get("published_at") or 0), reverse=True)
            chosen = [item["id"] for item in pool[:block.get("count") or 1]]
        elif pick == "aleatorio":
            count = block.get("count") or len(pool)
            count = min(count, len(pool))
            chosen = [item["id"] for item in rng.sample(pool, count)] if count else []
            if block_index < len(previous) and chosen == previous[block_index] and len(pool) > 1:
                others = [item["id"] for item in pool if item["id"] not in chosen]
                if others:
                    chosen[rng.randrange(count)] = rng.choice(others)
                else:
                    first, second = rng.sample(range(count), 2)
                    chosen[first], chosen[second] = chosen[second], chosen[first]
        else:
            count = block.get("count") or len(pool)
            chosen = [item["id"] for item in pool[:count]]
        picks.append(chosen)
    return picks


def _slide(item: dict, block: dict, cfg: dict, templates: dict) -> dict:
    duration = block.get("duration") or item.get("duration") or cfg.get("seconds") or 20
    duration = clean_duration(duration, 20)
    if duration == 0:
        duration = 20
    template_id = block.get("template") or item.get("template") or ("anuncio" if item.get("type") == "anuncio" else "mitad")
    template = templates.get(template_id) or templates.get("mitad")
    price = item.get("price") or ""
    if not cfg.get("show_price", True):
        price = ""
    image = item.get("image") or ""
    video = bool(item.get("video")) and bool(image)
    from urllib.parse import urlparse
    socials = {}
    for key, default in (("web", "https://www.detallsbymara.com"), ("instagram", "https://www.instagram.com/detallsbymara/"), ("facebook", "https://www.facebook.com/detallsbymara")):
        url = cfg.get("website" if key == "web" else key) or default
        path = urlparse(url).path.strip("/").split("/")[0]
        label = urlparse(url).netloc.removeprefix("www.") if key == "web" else ("@" if key == "instagram" else "/") + path
        socials[key] = {"url": url, "label": label}
    kind = item.get("type") or "tienda"
    handle = item.get("handle") or "@detallsbymara"
    if kind in ("instagram", "facebook"):
        handle = socials[kind]["label"]
    return {
        "id": item.get("id"),
        "type": item.get("type") or "tienda",
        "source": item.get("source") or "",
        "block": block.get("label") or "",
        "block_id": block.get("id") or "",
        "title": html.unescape(html.unescape(str(item.get("title") or ""))),
        "text": html.unescape(html.unescape(str(item.get("text") or ""))),
        "price": price,
        "kicker": item.get("kicker") or "",
        "handle": handle,
        "socials": socials,
        "when": item.get("when") or "",
        "image": image,
        "video": video,
        "fit": item.get("fit") or "cover",
        "qr_url": item.get("qr_url") or "https://www.detallsbymara.com/",
        "qr_title": item.get("qr_title") or "Escanea",
        "qr_hint": item.get("qr_hint") or "",
        "duration": duration,
        "template": template["id"] if template else "mitad",
        "layout": template["regions"] if template else [],
    }


def _expand(playlist: dict, picks: list, cfg: dict, media_ok) -> list:
    templates = {item["id"]: item for item in templates_for(playlist.get("templates"))}
    by_id = {item["id"]: item for item in playlist.get("items") or [] if isinstance(item, dict) and item.get("id")}
    slides = []
    loop = playlist.get("program", {}).get("loop") or []
    for block, chosen in zip(loop, picks):
        for index, item_id in enumerate(chosen, start=1):
            item = by_id.get(item_id)
            if not item or not eligible(item, media_ok):
                continue
            slides.append(_slide(item, block, cfg, templates))
            every = block.get("break_every") or 0
            if every and index % every == 0:
                for break_id in block.get("break_ids") or []:
                    extra = by_id.get(break_id)
                    if extra and eligible(extra, media_ok):
                        slides.append(_slide(extra, {"id": block.get("id"), "label": block.get("label") or "", "duration": 0, "template": ""}, cfg, templates))
        if chosen and block.get("break_every") and block.get("break_ids"):
            if not slides or slides[-1]["id"] not in (block.get("break_ids") or []):
                for break_id in block.get("break_ids") or []:
                    extra = by_id.get(break_id)
                    if extra and eligible(extra, media_ok):
                        slides.append(_slide(extra, {"id": block.get("id"), "label": block.get("label") or "", "duration": 0, "template": ""}, cfg, templates))
    return slides


def resolve(playlist: dict, cfg: dict, media_ok, reshuffle: bool = False):
    key = _selection_key(playlist, media_ok)
    with _cycle_lock:
        if _cycle["key"] != key:
            _cycle["key"] = key
            _cycle["pass"] = 0
            _cycle["picks"] = _pick_ids(playlist, media_ok, 0, key)
        elif reshuffle:
            _cycle["pass"] += 1
            _cycle["picks"] = _pick_ids(playlist, media_ok, _cycle["pass"], key, _cycle["picks"])
        picks = list(_cycle["picks"])
        pass_n = _cycle["pass"]
    slides = _expand(playlist, picks, cfg, media_ok)
    return slides, pass_n, templates_for(playlist.get("templates"))


def _self_check() -> None:
    data, dirty = migrate({"revision": 1, "items": []}, {"promo_every": 4, "promo_enabled": True, "seconds": 20})
    assert dirty and data["model"] == MODEL
    again, dirty_again = migrate(data, {})
    assert not dirty_again and again["program"]["loop"][0]["break_every"] == 4
    pieces = []
    for number in range(6):
        pieces.append(
            {
                "id": f"web-{number}",
                "type": "tienda",
                "source": "web",
                "enabled": True,
                "deleted": False,
                "title": f"Pieza {number}",
                "text": "texto",
                "price": "8,00 €",
                "image": f"/media/web/{number}.png",
                "video": False,
                "fit": "cover",
                "duration": 0,
                "template": "",
                "overrides": {},
                "kicker": "Hecho a mano",
                "handle": "@detallsbymara",
                "when": "",
                "qr_url": "https://www.detallsbymara.com/",
                "qr_title": "q",
                "qr_hint": "h",
            }
        )
    data["items"] = pieces + [item for item in data["items"] if item["id"] == "anuncio-web"]
    slides, _, templates = resolve(data, {"seconds": 20, "show_price": True}, lambda _path: True)
    assert slides[0]["duration"] == 20
    assert slides[0]["template"] == "mitad"
    assert slides[0]["layout"]
    assert any(item["id"] == "mitad" for item in templates)
    assert sum(slide["type"] == "anuncio" for slide in slides) >= 2
    apply_edit(data["items"][0], {"title": "Editada", "price": "3,00 €"})
    upsert_items(
        data,
        [
            {
                "id": "web-0",
                "type": "tienda",
                "source": "web",
                "title": "Desde la web",
                "price": "9,00 €",
                "text": "nuevo",
                "image": "/media/web/0.png",
            }
        ],
    )
    assert data["items"][0]["title"] == "Editada"
    assert data["items"][0]["price"] == "3,00 €"
    assert data["items"][0]["text"] == "nuevo"
    data["program"]["loop"] = [
        clean_block({"id": "a", "label": "cinco", "source": "tienda", "pick": "aleatorio", "count": 5, "template": "mitad"}, 0),
        clean_block({"id": "b", "label": "video", "source": "video", "pick": "fijos", "element_ids": ["vid-1"], "template": "completa"}, 1),
        clean_block({"id": "c", "label": "ocho", "source": "tienda", "pick": "aleatorio", "count": 8, "duration": 5}, 2),
        clean_block({"id": "d", "label": "ig", "source": "instagram", "pick": "orden", "count": 1}, 3),
    ]
    data["items"].append(
        {
            "id": "vid-1",
            "type": "video",
            "source": "panel",
            "enabled": True,
            "deleted": False,
            "title": "Video",
            "text": "",
            "price": "",
            "image": "/m.mp4",
            "video": True,
            "fit": "cover",
            "duration": 12,
            "template": "",
            "overrides": {},
            "kicker": "",
            "handle": "@detallsbymara",
            "when": "",
            "qr_url": "https://www.instagram.com/detallsbymara/",
            "qr_title": "",
            "qr_hint": "",
        }
    )
    data["items"].append(
        {
            "id": "ig-1",
            "type": "instagram",
            "source": "instagram",
            "enabled": True,
            "deleted": False,
            "title": "Post",
            "text": "hola",
            "price": "",
            "image": "/i.jpg",
            "video": False,
            "fit": "cover",
            "duration": 7,
            "template": "",
            "overrides": {},
            "kicker": "Instagram",
            "handle": "@detallsbymara",
            "when": "hoy",
            "qr_url": "https://www.instagram.com/p/x/",
            "qr_title": "",
            "qr_hint": "",
        }
    )
    slides, _, _ = resolve(data, {"seconds": 20, "show_price": True}, lambda _path: True)
    assert sum(slide["type"] == "tienda" and slide["block"] == "cinco" for slide in slides) == 5
    videos = [slide for slide in slides if slide["type"] == "video"]
    assert videos and videos[0]["duration"] == 12 and videos[0]["template"] == "completa"
    eights = [slide for slide in slides if slide["block"] == "ocho"]
    assert len(eights) == 6 and eights[0]["duration"] == 5
    assert any(slide["type"] == "instagram" and slide["duration"] == 7 for slide in slides)
    print("biblioteca ok", len(slides))


if __name__ == "__main__":
    _self_check()
