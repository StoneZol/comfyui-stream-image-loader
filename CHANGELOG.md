# Changelog

## Unreleased

### Added

- Drop an image onto an existing Stream Image Loader to replace its image using the node's current storage mode.
- Added an independent, opt-in setting to create Stream Image Loader when dropping an image onto empty canvas space.

### Fixed

- Images dragged from ComfyUI's Assets panel now use the original asset instead of the browser's preview copy. Dropping one on empty canvas space opens its embedded workflow when present, or creates Stream Image Loader when no workflow is present and the drop setting is enabled.
- The Ctrl+V and drag-and-drop settings now both appear in ComfyUI settings. Existing Ctrl+V preferences are preserved.
- Image drops with embedded workflow metadata still open as workflows.
