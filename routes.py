"""Uploads bypass ComfyUI's /upload/image endpoint, which writes to input/."""

import io
import re
from datetime import datetime
from pathlib import Path

import folder_paths
from aiohttp import web
from PIL import Image, UnidentifiedImageError
from server import PromptServer

from .store import MAX_UPLOAD, put

_SAFE = re.compile(r"[^\w .()-]+", re.UNICODE)
_TOKEN = re.compile(r"\{(date|time|datetime|name|stem|ext|counter)(?::([^{}]*))?\}")


def _part(value: str) -> str:
    value = _SAFE.sub("_", value).strip(" .")
    return value[:120].rstrip(" .") or "image"


def _save(data: bytes, original: str, pattern: str) -> str:
    input_dir = Path(folder_paths.get_input_directory()).resolve()
    source = Path(original.replace("\\", "/")).name
    suffix = Path(source).suffix.lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}:
        suffix = ".png"
    stem = _part(Path(source).stem)
    now = datetime.now()
    pieces = pattern.replace("\\", "/").split("/")
    if len(pieces) > 8:
        raise ValueError("Too many folders in filename pattern")

    def expand(piece: str, counter: int) -> str:
        def replace(match):
            token, fmt = match.groups()
            if token in {"date", "time", "datetime"}:
                default = {"date": "%Y-%m-%d", "time": "%H%M%S", "datetime": "%Y%m%d-%H%M%S"}[token]
                return now.strftime(fmt or default)
            if token == "counter":
                try:
                    return format(counter, fmt or "03d")
                except ValueError:
                    return str(counter)
            return {"name": source, "stem": stem, "ext": suffix.lstrip(".")}[token]
        return _part(_TOKEN.sub(replace, piece))

    # Reject traversal before sanitizing so malformed patterns never become paths.
    if any(p in {".", ".."} for p in pieces):
        raise ValueError("Invalid filename pattern")
    for counter in range(1, 100000):
        folder = input_dir.joinpath(*(expand(p, counter) for p in pieces[:-1] if p))
        if not folder.resolve().is_relative_to(input_dir):
            raise ValueError("Invalid input path")
        folder.mkdir(parents=True, exist_ok=True)
        basename = expand(pieces[-1] or "{stem}", counter)
        if basename.lower().endswith(suffix):
            basename = basename[: -len(suffix)]
        path = folder / f"{basename}{suffix}"
        try:
            with path.open("xb") as output:
                output.write(data)
            return path.relative_to(input_dir).as_posix()
        except FileExistsError:
            if "{counter" not in pattern:
                path = folder / f"{basename}_{counter:03d}{suffix}"
                try:
                    with path.open("xb") as output:
                        output.write(data)
                    return path.relative_to(input_dir).as_posix()
                except FileExistsError:
                    pass
    raise ValueError("Could not find a free filename")


@PromptServer.instance.routes.post("/stream_image_loader/upload")
async def upload(request):
    try:
        reader = await request.multipart()
        fields = {}
        data = None
        name = "image.png"
        async for part in reader:
            if part.name == "image":
                name = part.filename or name
                chunks = []
                size = 0
                while True:
                    chunk = await part.read_chunk()
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        return web.json_response({"error": "Image exceeds 50 MB"}, status=413)
                    chunks.append(chunk)
                data = b"".join(chunks)
            elif part.name in {"save", "pattern"}:
                fields[part.name] = (await part.text())[:500]
        if not data:
            return web.json_response({"error": "No image supplied"}, status=400)
        with Image.open(io.BytesIO(data)) as image:
            if image.width * image.height > 64_000_000:
                return web.json_response({"error": "Image exceeds 64 megapixels"}, status=400)
            image.verify()
        if fields.get("save") == "true":
            ref = "file:" + _save(data, name, fields.get("pattern") or "{date}/{stem}_{counter}")
        else:
            ref = "memory:" + put(data)
        return web.json_response({"ref": ref, "name": Path(name).name})
    except (ValueError, UnidentifiedImageError, OSError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
