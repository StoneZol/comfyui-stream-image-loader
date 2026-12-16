# Stream Image Loader

ComfyUI image loader with `IMAGE`, `MASK` and `METADATA` outputs. Its `keep_in_memory` switch is **on by default**. Use **Choose image** to upload; this path does not write the file to ComfyUI's `input/` directory.

## Source metadata

The optional third output (`metadata`, type `METADATA`) carries one dictionary per source file, shared across frames. Connect it directly to a compatible metadata input. Image processing nodes only need the image connection. Saving the source metadata requires a saver that explicitly accepts it.

| Key | Contents |
| --- | --- |
| `format` | Pillow source format, such as PNG or JPEG |
| `prompt` | Decoded ComfyUI prompt dictionary, or null |
| `extra_pnginfo` | Other fields, including `workflow` when present. JSON values are decoded. |
| `text` | Original PNG text and recognized ComfyUI EXIF fields as strings, including malformed JSON |
| `exif_base64` | Original EXIF bytes encoded as Base64, or null |

Both storage modes read the active source before EXIF orientation correction. After a MaskEditor edit the active source is the edited file, which may lack the original tags. Files without embedded text return empty text dictionaries. This output can contain private workflow and EXIF information.

## What the switch does

With `keep_in_memory` **off**, the upload is saved under `input/` and appears in **Assets → Imported**.

![Saved upload in Assets with keep_in_memory off](docs/1.0.0/0.png)

With `keep_in_memory` **on**, a newly chosen image stays in the server's memory cache. In this example, the new image is a screenshot of the first step; the original saved image remains in Assets.

![New image loaded in memory while the previously saved asset remains](docs/1.0.0/1.png)

The dated subfolder under `input/` still contains only the image saved in the first step. Switching to memory mode does not delete files that were already saved.

![Input folder showing the previously saved image without an extra copy](docs/1.0.0/2.png)

The image preview appears inside the node in ComfyUI Nodes 2.0. It also reloads from the image reference when a workflow is reopened while that image is still available.

Turn the switch off to save the uploaded image under `input/`. `filename_pattern` supports `{date}`, `{time}`, `{datetime}`, `{name}`, `{stem}`, `{ext}`, and `{counter}`. Date tokens accept `strftime` formats, such as `{date:%Y-%m-%d}`. Slashes create subfolders. The default is `{date}/{stem}_{counter}`. Existing files are never overwritten.

For `portrait.webp`, `{name}` is `portrait.webp`, `{stem}` is `portrait`, and `{ext}` is `webp`. The original file extension is appended automatically when saving, so `{stem}` is usually the useful token in a filename mask.

Saved uploads appear in the input Assets list immediately. With this node selected, `Ctrl+V` pastes a clipboard image into the node using its current storage mode.

To make pasted images create this node instead of ComfyUI's **Load Image**, enable **Use Stream Image Loader for pasted images** under **Settings → OTHER → Stream Image Loader**. The setting is off by default and affects image pastes onto the canvas; choosing **Load Image** manually remains available.

Drag an image onto an existing **Stream Image Loader** to replace its image using that node's current storage mode. To make a single image dropped onto empty canvas space create **Stream Image Loader** instead of **Load Image**, enable the separate **Use Stream Image Loader for dropped images** setting in the same section. It is off by default. Images containing workflow metadata still open as workflows; multi-file drops and Alt-drops keep ComfyUI's native behavior.

Dragging an image from ComfyUI's **Assets** panel uses the original asset instead of the browser's preview copy. On empty canvas space, an asset containing workflow metadata opens its workflow; an asset without workflow metadata creates Stream Image Loader when the drop setting is enabled. Dropping either asset directly onto an existing Stream Image Loader replaces its image.

![ComfyUI setting that creates Stream Image Loader for pasted images](docs/1.0.0/3.png)

**Open Input Folder** opens the selected saved image's subfolder. If the image is in memory or no image is selected, it opens the root `input/` directory. **Info** explains storage modes, filename tokens, and controls inside the node.

The native **Open in MaskEditor | Image Canvas** action works with this node. ComfyUI's MaskEditor saves four edited layers under `input/` (sometimes in a subfolder). With `keep_in_memory` on, the edited result is copied to the server's memory cache. When a new image replaces it in this node, its four editor files are removed. Reopen the MaskEditor before replacing the image if you want to keep editing that mask.

In-memory images remain available for repeated queue runs while the server keeps them in its bounded upload cache (512 MB). After a server restart or cache eviction, select the image again. Saved images remain in `input/` and can be used after restart. Changing the switch reuploads the currently selected image. After editing the filename pattern, choose the image again to use the new pattern. A saved copy already written to disk stays there.

Install this directory in `ComfyUI/custom_nodes/`, install `requirements.txt` in the same Python environment as ComfyUI, restart ComfyUI, and add **image → Stream Image Loader**. PyTorch and aiohttp come from ComfyUI.

Uploads through the ordinary **Load Image** node still use ComfyUI's regular disk-writing endpoint; this behavior applies only to **Stream Image Loader**.
