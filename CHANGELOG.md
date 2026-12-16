# Changelog

## 1.2.0 - 2026-12-16

- Added a native DICT output for flat ComfyUI source metadata from memory and disk uploads. Existing image and mask sockets keep their positions.

## 1.1.0 - 2026-12-13

### Added

- Drag an image from the file manager or ComfyUI's Assets panel onto an existing Stream Image Loader to replace its image using the node's current storage mode.
- Added a separate, opt-in setting to create Stream Image Loader when dropping an image without workflow metadata onto empty canvas space.

### Fixed

- Assets panel drops use the original image, preserving embedded workflow metadata. Dropping an image with workflow metadata onto empty canvas space opens that workflow.
- Drops onto Stream Image Loader are recognized in both the classic canvas and Nodes 2.0.
- The existing Ctrl+V setting remains visible alongside the new drag-and-drop setting; saved Ctrl+V preferences are preserved.
