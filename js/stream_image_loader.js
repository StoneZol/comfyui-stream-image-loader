import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const NODE = "StreamImageLoader";
const PREVIEW_WIDGET = "stream_image_preview";
const PREVIEW_MIN_HEIGHT = 228;

function widget(node, name) {
  return node.widgets?.find((item) => item.name === name);
}

function clipboardImage(event) {
  const file = [...(event.clipboardData?.files || [])].find((item) => item.type.startsWith("image/"));
  if (file) return file;
  for (const item of event.clipboardData?.items || []) {
    if (item.kind === "file" && item.type.startsWith("image/")) return item.getAsFile();
  }
  return null;
}

function selectedStreamNode() {
  const selected = Object.values(app.canvas?.selected_nodes || {});
  return selected.length === 1 && selected[0].type === NODE ? selected[0] : null;
}

function installPasteHandler() {
  if (window.__streamImageLoaderPasteInstalled) return;
  window.__streamImageLoaderPasteInstalled = true;
  document.addEventListener("paste", (event) => {
    const target = event.target;
    if (target instanceof Element && target.closest("input, textarea, [contenteditable='true']")) return;
    const node = selectedStreamNode();
    if (!node?._streamUpload) return;
    const file = clipboardImage(event);
    if (!file) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    void node._streamUpload(file);
  }, true);
}

function ensureStyles() {
  if (document.getElementById("stream-image-loader-styles")) return;
  const style = document.createElement("style");
  style.id = "stream-image-loader-styles";
  style.textContent = `
    .stream-image-preview {
      display: flex; flex: 1; flex-direction: column; box-sizing: border-box;
      min-height: ${PREVIEW_MIN_HEIGHT}px; padding: 8px 8px 0;
      color: var(--color-foreground, var(--fg-color, inherit));
    }
    .stream-image-preview-frame {
      position: relative; flex: 1; min-height: 0; overflow: hidden; border-radius: 4px;
    }
    .stream-image-preview-frame img {
      position: absolute; inset: 0; display: block; width: 100%; height: 100%;
      object-fit: contain; object-position: center;
    }
    .stream-image-preview-caption {
      padding-top: 8px; text-align: center; font-size: 13px; line-height: 20px;
    }
    .lg-node-widgets:has(.stream-image-preview) {
      flex: 1; align-content: stretch;
    }
    .lg-node-widgets [data-widget-name="${PREVIEW_WIDGET}"]:has(.stream-image-preview) {
      display: flex; margin-inline-end: -12px;
    }
    .lg-node-widgets [data-widget-name="${PREVIEW_WIDGET}"]:has(.stream-image-preview) > div:first-child {
      display: none;
    }
    .lg-node-widgets [data-widget-name="${PREVIEW_WIDGET}"] > div:has(.stream-image-preview),
    .lg-node-widgets div:has(> .stream-image-preview) {
      display: flex; flex: 1; min-width: 0; min-height: 0;
    }
    .lg-node-widgets div:has(> .stream-image-preview) {
      flex-direction: column;
    }
  `;
  document.head.appendChild(style);
}

function growToFit(node) {
  const minimum = node.computeSize?.();
  const current = node.size || minimum;
  if (minimum && current) {
    const width = Math.max(current[0] || 0, minimum[0] || 0, 360);
    const height = Math.max(current[1] || 0, minimum[1] || 0, 440);
    if (width !== current[0] || height !== current[1]) node.setSize([width, height]);
  }
  node.setDirtyCanvas?.(true, true);
}

function attachPreview(node) {
  if (node._streamPreview) return;
  ensureStyles();
  const element = document.createElement("div");
  element.className = "stream-image-preview";
  const frame = document.createElement("div");
  frame.className = "stream-image-preview-frame";
  const image = document.createElement("img");
  image.alt = "Uploaded image preview";
  image.draggable = false;
  image.style.display = "none";
  const caption = document.createElement("div");
  caption.className = "stream-image-preview-caption";
  caption.textContent = "Choose an image";
  image.addEventListener("load", () => {
    image.style.display = "block";
    caption.textContent = `${image.naturalWidth} × ${image.naturalHeight}`;
  });
  image.addEventListener("error", () => {
    image.style.display = "none";
    caption.textContent = "Preview unavailable — choose the image again";
  });
  frame.append(image);
  element.append(frame, caption);
  node.addDOMWidget(PREVIEW_WIDGET, PREVIEW_WIDGET, element, {
    serialize: false,
    margin: 0,
    getMinHeight: () => PREVIEW_MIN_HEIGHT,
    getHeight: () => "100%",
  });
  node._streamPreview = { image, caption };
  growToFit(node);
}

function updatePreview(node) {
  const preview = node._streamPreview;
  if (!preview) return;
  const ref = widget(node, "image_ref")?.value;
  if (!ref) {
    preview.image.removeAttribute("src");
    preview.image.style.display = "none";
    preview.caption.textContent = "Choose an image";
    return;
  }
  preview.caption.textContent = "Loading preview…";
  preview.image.src = api.apiURL(`/stream_image_loader/preview?${new URLSearchParams({ ref })}`);
}

app.registerExtension({
  name: "StreamImageLoader.upload",
  setup() {
    installPasteHandler();
  },
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE) return;
    const originalCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function (...args) {
      const result = originalCreated?.apply(this, args);
      const ref = widget(this, "image_ref");
      if (ref) {
        ref.hidden = true;
        if (ref.element) ref.element.style.display = "none";
      }
      const picker = document.createElement("input");
      picker.type = "file";
      picker.accept = "image/*";
      picker.style.display = "none";
      document.body.appendChild(picker);
      let selectedFile = null;
      let uploadNumber = 0;

      const upload = async (file) => {
        const currentUpload = ++uploadNumber;
        const button = widget(this, "Choose image");
        if (button) button.name = "Uploading…";
        try {
          const form = new FormData();
          form.append("image", file);
          form.append("save", String(!widget(this, "keep_in_memory")?.value));
          form.append("pattern", widget(this, "filename_pattern")?.value || "{date}/{stem}_{counter}");
          const response = await api.fetchApi("/stream_image_loader/upload", { method: "POST", body: form });
          const payload = await response.json();
          if (!response.ok) throw new Error(payload.error || `Upload failed (${response.status})`);
          if (currentUpload !== uploadNumber) return;
          ref.value = payload.ref;
          selectedFile = file;
          updatePreview(this);
          if (payload.ref.startsWith("file:")) {
            // Same refresh path the frontend uses after a native input upload.
            api.dispatchEvent(new CustomEvent("assets.seed.completed", {
              detail: { phase: "full", created: 1 },
            }));
          }
          if (button) button.name = payload.name;
        } catch (error) {
          if (currentUpload !== uploadNumber) return;
          if (button) button.name = "Choose image";
          window.alert(`Stream Image Loader: ${error.message}`);
        }
      };

      this.addWidget("button", "Choose image", null, () => picker.click(), { serialize: false });
      this._streamUpload = upload;
      this.pasteFile = (file) => upload(file);
      this.pasteFiles = (files) => {
        const file = [...files].find((item) => item.type?.startsWith("image/"));
        return file ? upload(file) : undefined;
      };
      attachPreview(this);
      picker.addEventListener("change", () => {
        if (picker.files?.[0]) upload(picker.files[0]);
        picker.value = "";
      });

      const mode = widget(this, "keep_in_memory");
      if (mode) {
        const previous = mode.callback;
        mode.callback = (...values) => {
          previous?.apply(mode, values);
          if (selectedFile) upload(selectedFile);
        };
      }

      const oldRemoved = this.onRemoved;
      this.onRemoved = (...values) => {
        oldRemoved?.apply(this, values);
        picker.remove();
      };
      queueMicrotask(() => updatePreview(this));
      return result;
    };

    const originalConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function (...args) {
      const result = originalConfigure?.apply(this, args);
      queueMicrotask(() => updatePreview(this));
      return result;
    };
  },
});
