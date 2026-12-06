"""Uploads bypass ComfyUI's /upload/image endpoint, which writes to input/."""

import io
import logging
import os
import platform
import re
import subprocess
from datetime import datetime
from pathlib import Path

import folder_paths
from aiohttp import web
from PIL import Image, UnidentifiedImageError
from server import PromptServer

from .store import MAX_UPLOAD, get, put
from .nodes import _saved_path

_SAFE = re.compile(r"[^\w .()-]+", re.UNICODE)
_TOKEN = re.compile(r"\{(date|time|datetime|name|stem|ext|counter)(?::([^{}]*))?\}")
_EDITOR_NAME = re.compile(r"clipspace-painted-masked-(\d+(?: \(\d+\))?)\.png")
_logger = logging.getLogger(__name__)


def _part(value: str) -> str:
    value = _SAFE.sub("_", value).strip(" .")
    return value[:120].rstrip(" .") or "image"


def _folder_for_ref(ref: str) -> Path:
    root = Path(folder_paths.get_input_directory()).resolve()
    if ref.startswith("file:"):
        path = _saved_path(ref[5:])
        if not path.is_file():
            raise FileNotFoundError("Saved input image is missing")
        return path.parent
    if not ref or ref.startswith("memory:"):
        return root
    raise ValueError("Invalid image reference")


def _editor_files(relative: str) -> list[Path]:
    path = _saved_path(relative)
    match = _EDITOR_NAME.fullmatch(path.name)
    if not match:
        raise ValueError("Invalid MaskEditor image")
    suffix = match.group(1)
    return [path.parent / f"clipspace-{layer}-{suffix}.png" for layer in
            ("mask", "paint", "painted", "painted-masked")]


def _open_folder(path: Path) -> None:
    system = platform.system()
    if system == "Windows":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif system == "Darwin":
        subprocess.Popen(["open", str(path)], close_fds=True)
    else:
        subprocess.Popen(["xdg-open", str(path)], close_fds=True)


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
            relative = _save(data, name, fields.get("pattern") or "{date}/{stem}_{counter}")
            ref = "file:" + relative
            asset_manager = getattr(PromptServer.instance, "asset_manager", None)
            if asset_manager is not None:
                try:
                    asset_manager.register_upload(
                        abs_path=str(_saved_path(relative)),
                        name=Path(relative).name,
                        upload_type="input",
                        subfolder=Path(relative).parent.as_posix() if "/" in relative else "",
                        content_written=True,
                    )
                except Exception:
                    _logger.exception("Could not register uploaded image in Assets: %s", relative)
        else:
            ref = "memory:" + put(data)
        return web.json_response({"ref": ref, "name": Path(name).name})
    except (ValueError, UnidentifiedImageError, OSError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


@PromptServer.instance.routes.get("/stream_image_loader/preview")
async def preview(request):
    ref = request.query.get("ref", "")
    if ref.startswith("memory:"):
        data = get(ref[7:])
        if data is None:
            return web.Response(status=404, text="Image is no longer in memory")
    elif ref.startswith("file:"):
        try:
            data = _saved_path(ref[5:]).read_bytes()
        except (ValueError, OSError):
            return web.Response(status=404, text="Saved image is missing")
    else:
        return web.Response(status=400, text="Invalid image reference")
    try:
        with Image.open(io.BytesIO(data)) as image:
            channel = request.query.get("channel")
            if channel in {"rgb", "a"}:
                result = io.BytesIO()
                if channel == "rgb":
                    image.convert("RGB").save(result, format="PNG")
                else:
                    rgba = image.convert("RGBA")
                    alpha = Image.new("RGBA", rgba.size)
                    alpha.putalpha(rgba.getchannel("A"))
                    alpha.save(result, format="PNG")
                data = result.getvalue()
                media_type = "image/png"
            else:
                media_type = Image.MIME.get(image.format, "application/octet-stream")
    except (UnidentifiedImageError, OSError):
        return web.Response(status=400, text="Invalid image")
    return web.Response(body=data, content_type=media_type, headers={"Cache-Control": "no-store"})


@PromptServer.instance.routes.post("/stream_image_loader/adopt_mask")
async def adopt_mask(request):
    try:
        body = await request.json()
        relative = str(body.get("image", ""))
        path = _editor_files(relative)[-1]
        if path.stat().st_size > MAX_UPLOAD:
            return web.json_response({"error": "Edited image exceeds 50 MB"}, status=413)
        data = path.read_bytes()
        with Image.open(io.BytesIO(data)) as image:
            if image.width * image.height > 64_000_000:
                return web.json_response({"error": "Edited image exceeds 64 megapixels"}, status=400)
            image.verify()
        return web.json_response({"ref": "memory:" + put(data, source=relative)})
    except (ValueError, FileNotFoundError, UnidentifiedImageError, OSError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


@PromptServer.instance.routes.post("/stream_image_loader/release_mask")
async def release_mask(request):
    try:
        body = await request.json()
        paths = _editor_files(str(body.get("image", "")))
        deleted = 0
        for path in paths:
            if path.is_file():
                path.unlink()
                deleted += 1
        return web.json_response({"deleted": deleted})
    except (ValueError, OSError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


@PromptServer.instance.routes.post("/stream_image_loader/open_folder")
async def open_input_folder(request):
    try:
        body = await request.json()
        folder = _folder_for_ref(str(body.get("image_ref", "")))
        if body.get("open") is True:
            _open_folder(folder)
        return web.json_response({"ok": True, "folder": str(folder)})
    except (ValueError, FileNotFoundError, OSError) as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=400)
