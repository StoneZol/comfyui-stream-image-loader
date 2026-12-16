"""Mirror ComfyUI's getWorkflowDataFromFile for image inputs."""

import json
import logging
import struct
import zlib
from pathlib import Path

from PIL.PngImagePlugin import MAX_TEXT_CHUNK, MAX_TEXT_MEMORY


def _png(stream):
    # Pillow's image.text decodes tEXt as Latin-1 and includes zTXt.
    # Comfy decodes UTF-8 and also accepts the custom comf chunk.
    fields = {}
    stream.seek(8)
    total = 0
    while len(header := stream.read(8)) == 8:
        size, kind = struct.unpack(">I4s", header)
        if kind == b"IEND":
            break
        if kind not in (b"tEXt", b"comf", b"iTXt"):
            stream.seek(size + 4, 1)
            continue
        if size > MAX_TEXT_MEMORY:
            raise ValueError("Oversized PNG metadata chunk")
        data = stream.read(size)
        stream.seek(4, 1)
        key, sep, body = data.partition(b"\0")
        if not sep:
            continue
        if kind == b"iTXt":
            if len(body) < 2:
                continue
            flag, method = body[:2]
            parts = body[2:].split(b"\0", 2)
            if len(parts) != 3:
                continue
            body = parts[-1]
            if flag == 1:
                if method:
                    continue
                try:
                    decoder = zlib.decompressobj()
                    body = decoder.decompress(body, MAX_TEXT_CHUNK + 1)
                    if not decoder.eof or len(body) > MAX_TEXT_CHUNK:
                        continue
                except zlib.error:
                    continue
        total += len(body)
        if total > MAX_TEXT_MEMORY:
            raise ValueError("Oversized PNG metadata")
        fields[key.decode("latin1")] = body.decode("utf-8-sig", "replace")
    return fields


def read_metadata(image, source):
    try:
        if image.format == "PNG":
            if isinstance(source, Path):
                with source.open("rb") as stream:
                    return _png(stream)
            position = source.tell()
            try:
                return _png(source)
            finally:
                source.seek(position)
        if image.format not in ("WEBP", "AVIF"):
            return {}
        fields = {}
        for value in image.getexif().values():
            if isinstance(value, str):
                key, sep, body = value.partition(":")
                if sep:
                    fields[key] = body
        result = {}
        for key in ("prompt", "workflow"):
            value = fields.get(key) or fields.get(key.title())
            if value is None:
                continue
            if image.format == "AVIF":
                try:
                    value = json.dumps(json.loads(value), ensure_ascii=False, separators=(",", ":"))
                except (ValueError, RecursionError):
                    continue
            result[key] = value
        return result
    except (OSError, ValueError, TypeError, SyntaxError, EOFError) as exc:
        logging.warning("Stream Image Loader: cannot read metadata: %s", exc)
        return {}
