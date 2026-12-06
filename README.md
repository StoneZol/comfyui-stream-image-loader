# Stream Image Loader

![Store banner](docs/img/prev.png)

ComfyUI image loader with `IMAGE` and `MASK` outputs. Its `keep_in_memory` switch is **on by default**. Use **Choose image** to upload; this path does not write the file to ComfyUI's `input/` directory.

The image preview appears inside the node in ComfyUI Nodes 2.0. It also reloads from the image reference when a workflow is reopened while that image is still available.

Turn the switch off to save the uploaded image under `input/`. `filename_pattern` supports `{date}`, `{time}`, `{datetime}`, `{name}`, `{stem}`, `{ext}`, and `{counter}`. Date tokens accept `strftime` formats, such as `{date:%Y-%m-%d}`. Slashes create subfolders. The default is `{date}/{stem}_{counter}`. Existing files are never overwritten.

For `portrait.webp`, `{name}` is `portrait.webp`, `{stem}` is `portrait`, and `{ext}` is `webp`. The original file extension is appended automatically when saving, so `{stem}` is usually the useful token in a filename mask.

Saved uploads appear in the input Assets list immediately. With this node selected, `Ctrl+V` pastes a clipboard image into the node using its current storage mode.

**Open Input Folder** opens the selected saved image's subfolder. If the image is in memory or no image is selected, it opens the root `input/` directory. **Info** explains storage modes, filename tokens, and controls inside the node.

The native **Open in MaskEditor | Image Canvas** action works with this node. ComfyUI's MaskEditor saves four edited layers under `input/` (sometimes in a subfolder). With `keep_in_memory` on, the edited result is copied to the server's memory cache. When a new image replaces it in this node, its four editor files are removed. Reopen the MaskEditor before replacing the image if you want to keep editing that mask.

In-memory images remain available for repeated queue runs while the server keeps them in its bounded upload cache (512 MB). After a server restart or cache eviction, select the image again. Saved images remain in `input/` and can be used after restart. Changing the switch reuploads the currently selected image. After editing the filename pattern, choose the image again to use the new pattern. A saved copy already written to disk stays there.

Install this directory in `ComfyUI/custom_nodes/`, install `requirements.txt` in the same Python environment as ComfyUI, restart ComfyUI, and add **image → Stream Image Loader**. PyTorch and aiohttp come from ComfyUI.

Uploads through the ordinary **Load Image** node still use ComfyUI's regular disk-writing endpoint; this behavior applies only to **Stream Image Loader**.
