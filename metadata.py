"""Source metadata shared by all frames of one upload."""

import base64
import json
import logging


def _decode(value):
    try:
        return json.loads(value)
    except (ValueError, RecursionError):
        return value


def read_metadata(image):
    fields = {}
    raw_exif = image.info.get("exif")
    try:
        if image.format == "PNG":
            # Pillow reads text chunks after IDAT only when the image is loaded.
            fields.update(image.text)
            raw_exif = image.info.get("exif", raw_exif)
        if raw_exif:
            for tag, value in image.getexif().items():
                if not isinstance(value, str) or tag > 0x0110:
                    continue
                key, sep, body = value.partition(":")
                if sep and (key in ("prompt", "workflow", "parameters") or
                            (tag < 0x0110 and isinstance(_decode(body), (dict, list)))):
                    fields.setdefault(key, body)
    except (OSError, ValueError, TypeError, SyntaxError, EOFError) as exc:
        logging.warning("Stream Image Loader: incomplete metadata: %s", exc)

    prompt = _decode(fields.get("prompt", ""))
    return {
        "format": image.format,
        "prompt": prompt if isinstance(prompt, dict) else None,
        "extra_pnginfo": {k: _decode(v) for k, v in fields.items() if k != "prompt"},
        "text": fields,
        "exif_base64": base64.b64encode(raw_exif).decode("ascii") if raw_exif else None,
    }
