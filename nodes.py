"""Image loader with optional disk-free uploads."""

import io
import re
from pathlib import Path

import folder_paths
import numpy as np
import torch
from PIL import Image, ImageOps, ImageSequence

from .metadata import read_metadata
from .store import get, source_of


class StreamImageLoader:
    CATEGORY = "image"
    FUNCTION = "load_image"
    RETURN_TYPES = ("IMAGE", "MASK", "DICT")
    RETURN_NAMES = ("image", "mask", "metadata")
    DESCRIPTION = "Upload an image in memory, or save it under input/ with a filename pattern."

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "keep_in_memory": ("BOOLEAN", {"default": True, "tooltip": "ON: no file in input/. Re-select after a server restart. OFF: save in input/."}),
            "filename_pattern": ("STRING", {"default": "{date}/{stem}_{counter}", "tooltip": "Used when saving. Tokens: {date}, {time}, {datetime}, {name}, {stem}, {ext}, {counter}. / creates subfolders."}),
            "image_ref": ("STRING", {"default": "", "tooltip": "Set by the Choose Image button."}),
            "image": ("STRING", {"default": "", "tooltip": "Used by ComfyUI's MaskEditor."}),
        }}

    @classmethod
    def IS_CHANGED(cls, keep_in_memory, filename_pattern, image_ref, image=""):
        return _effective_ref(keep_in_memory, image_ref, image)

    @classmethod
    def VALIDATE_INPUTS(cls, keep_in_memory, filename_pattern, image_ref, image=""):
        image_ref = _effective_ref(keep_in_memory, image_ref, image)
        if not image_ref:
            return "Choose an image first"
        if image_ref.startswith("memory:"):
            return True if get(image_ref[7:]) is not None else "Image is no longer in memory. Choose it again."
        if image_ref.startswith("file:"):
            try:
                return True if _saved_path(image_ref[5:]).is_file() else "Saved input image is missing. Choose it again."
            except ValueError:
                return "Invalid saved image path"
        return "Invalid image reference"

    def load_image(self, keep_in_memory, filename_pattern, image_ref, image=""):
        image_ref = _effective_ref(keep_in_memory, image_ref, image)
        if image_ref.startswith("memory:"):
            data = get(image_ref[7:])
            if data is None:
                raise ValueError("Image is no longer in memory. Choose it again.")
            source = io.BytesIO(data)
        elif image_ref.startswith("file:"):
            source = _saved_path(image_ref[5:])
        else:
            raise ValueError("Choose an image first")

        images, masks = [], []
        with Image.open(source) as image:
            metadata = read_metadata(image, source)
            dimensions = None
            for frame in ImageSequence.Iterator(image):
                frame = ImageOps.exif_transpose(frame)
                rgb = frame.convert("RGB")
                if dimensions is None:
                    dimensions = rgb.size
                if rgb.size != dimensions:
                    continue
                images.append(torch.from_numpy(np.asarray(rgb, dtype=np.float32) / 255.0).unsqueeze(0))
                if "A" in frame.getbands():
                    alpha = np.asarray(frame.getchannel("A"), dtype=np.float32) / 255.0
                    masks.append((1.0 - torch.from_numpy(alpha)).unsqueeze(0))
                else:
                    masks.append(torch.zeros((1, 64, 64), dtype=torch.float32))
        if not images:
            raise ValueError("Image contains no supported frames")
        return torch.cat(images), torch.cat(masks), metadata


def _effective_ref(keep_in_memory: bool, image_ref: str, image: str) -> str:
    # MaskEditor writes the edited image to its `image` widget. Its files can be
    # in input/ directly or in a subfolder, depending on the ComfyUI version.
    if isinstance(image, str):
        path = re.sub(r"\s*\[input\]$", "", image.strip()).replace("\\", "/")
        if re.fullmatch(r"(?:[^/]+/)*clipspace-painted-masked-[^/]+\.png", path):
            if (keep_in_memory and image_ref.startswith("memory:")
                    and source_of(image_ref[7:]) == path):
                return image_ref
            return f"file:{path}"
    return image_ref


def _saved_path(relative: str) -> Path:
    root = Path(folder_paths.get_input_directory()).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Image path is outside input directory")
    return path


NODE_CLASS_MAPPINGS = {"StreamImageLoader": StreamImageLoader}
NODE_DISPLAY_NAME_MAPPINGS = {"StreamImageLoader": "Stream Image Loader"}
