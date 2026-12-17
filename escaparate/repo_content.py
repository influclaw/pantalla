"""Importa la programación y los medios de un repositorio de contenido."""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile

import biblioteca

IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
VIDEOS = {".mp4", ".webm", ".mov", ".m4v"}


def git(*args):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    command = ["git"]
    if os.name == "nt":
        env.pop("GIT_SSL_CAINFO", None)
        command.extend(["-c", "http.sslBackend=schannel", "-c", "http.schannelUseSSLCAInfo=false"])
    return subprocess.run([*command, *args], env=env, check=True, capture_output=True,
                          text=True, timeout=100).stdout.strip()


def location(url, branch):
    match = re.fullmatch(r"https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?", url, re.ASCII)
    if not match or any(part in (".", "..") for part in match.groups()):
        raise ValueError("Usa una URL HTTPS de GitHub sin credenciales.")
    if not branch or branch.startswith("-"):
        raise ValueError("La rama indicada no es válida.")
    git("check-ref-format", "refs/heads/" + branch)
    return f"https://github.com/{match[1]}/{match[2]}.git"


def read_content(root):
    manifest = root / "playlist.json"
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError("Falta playlist.json en la raíz del repositorio.")
    raw = json.loads(manifest.read_text(encoding="utf-8-sig"))
    if isinstance(raw, list):
        raw = {"items": raw}
    if not isinstance(raw, dict) or not isinstance(raw.get("items", []), list):
        raise ValueError("playlist.json debe contener un objeto y una lista items opcional.")
    loop = None
    if "program" in raw:
        program = raw["program"]
        if not isinstance(program, dict) or not isinstance(program.get("loop"), list) or not program["loop"]:
            raise ValueError("program.loop debe contener al menos un bloque.")
        if len(program["loop"]) > 100 or any(not isinstance(block, dict) for block in program["loop"]):
            raise ValueError("program.loop debe contener hasta 100 bloques válidos.")
        loop = biblioteca.clean_program(program)

    paths = {}
    for folder in ("imagenes", "videos"):
        directory = root / folder
        if directory.is_symlink():
            raise ValueError(f"{folder} debe ser una carpeta del repositorio.")
        if directory.is_dir():
            for path in sorted(directory.rglob("*")):
                if path.is_file() and not path.is_symlink() and path.suffix.lower() in IMAGES | VIDEOS:
                    paths[path.relative_to(root).as_posix()] = {}
    for entry in raw.get("items", []):
        if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
            raise ValueError("Cada entrada de items necesita un campo file.")
        relative = PurePosixPath(entry["file"])
        if relative.is_absolute() or ".." in relative.parts or "\\" in entry["file"] or ":" in entry["file"]:
            raise ValueError("Usa rutas relativas al repositorio en el campo file.")
        source = root.joinpath(*relative.parts)
        if not source.resolve().is_relative_to(root.resolve()) or source.is_symlink() or not source.is_file():
            raise ValueError(f"El archivo indicado no está en el repositorio: {relative}.")
        if source.suffix.lower() not in IMAGES | VIDEOS:
            raise ValueError(f"Formato multimedia no admitido: {relative}.")
        paths[relative.as_posix()] = entry
    return loop, paths


def stage_media(root, uploads, paths):
    built = []
    ids = set()
    for relative, entry in paths.items():
        source = root / relative
        if not source.resolve().is_relative_to(root.resolve()):
            raise ValueError("Un archivo multimedia apunta fuera del repositorio.")
        if source.stat().st_size == 0:
            raise ValueError(f"Archivo multimedia vacío: {relative}.")
        path_hash = hashlib.sha256(relative.encode()).hexdigest()[:12]
        with source.open("rb") as stream:
            if stream.read(80).startswith(b"version https://git-lfs.github.com/spec/"):
                raise ValueError(f"{relative} es un puntero Git LFS. Instala Git LFS en la Raspberry.")
            stream.seek(0)
            content_hash = hashlib.file_digest(stream, "sha256").hexdigest()[:16]
        default_id = (biblioteca.slug(source.stem, "archivo") if "/" not in relative
                      else f"{biblioteca.slug(source.stem, 'archivo')[:30]}-{path_hash}")
        ident = "repo-" + biblioteca.slug(entry.get("id") or default_id, default_id)
        if ident in ids:
            raise ValueError(f"Identificador repetido en playlist.json: {ident}.")
        ids.add(ident)
        ext = source.suffix.lower()
        target = uploads / f"repo-{path_hash}-{content_hash}{ext}"
        if not target.exists():
            with tempfile.NamedTemporaryFile(dir=uploads, delete=False) as temp:
                temp_path = Path(temp.name)
            try:
                shutil.copyfile(source, temp_path)
                os.replace(temp_path, target)
            finally:
                temp_path.unlink(missing_ok=True)
        built.append({
            "id": ident, "enabled": True, "deleted": False, "source": "repo",
            "type": "video" if ext in VIDEOS else "imagen", "repo_path": relative,
            "title": str(entry.get("title") or source.stem)[:140],
            "text": str(entry.get("text") or "")[:600], "price": str(entry.get("price") or "")[:24],
            "image": f"/media/uploads/{target.name}", "video": ext in VIDEOS,
            "fit": "portrait" if entry.get("fit") == "portrait" else "cover",
            "duration": biblioteca.clean_duration(entry.get("duration")),
            "template": str(entry.get("template") or "")[:48],
            "qr_url": str(entry.get("qr") or "https://www.detallsbymara.com/")[:300],
        })
    return built
