import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const NODE = "StreamImageLoader";

function widget(node, name) {
  return node.widgets?.find((item) => item.name === name);
}

app.registerExtension({
  name: "StreamImageLoader.upload",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE) return;
    const original = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function (...args) {
      const result = original?.apply(this, args);
      const ref = widget(this, "image_ref");
      if (ref) ref.hidden = true;

      const picker = document.createElement("input");
      picker.type = "file";
      picker.accept = "image/*";
      picker.style.display = "none";
      document.body.appendChild(picker);
      let selectedFile = null;
      let previewUrl = null;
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
          if (previewUrl) URL.revokeObjectURL(previewUrl);
          previewUrl = URL.createObjectURL(file);
          const image = new Image();
          image.onload = () => this.setDirtyCanvas(true, true);
          image.src = previewUrl;
          this.imgs = [image];
          this.setDirtyCanvas(true, true);
          if (button) button.name = payload.name;
        } catch (error) {
          if (currentUpload !== uploadNumber) return;
          if (button) button.name = "Choose image";
          window.alert(`Stream Image Loader: ${error.message}`);
        }
      };

      this.addWidget("button", "Choose image", null, () => picker.click(), { serialize: false });
      picker.addEventListener("change", () => {
        if (picker.files?.[0]) upload(picker.files[0]);
        picker.value = "";
      });

      // Reupload when switching mode; editing a pattern never creates files by itself.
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
        if (previewUrl) URL.revokeObjectURL(previewUrl);
      };
      return result;
    };
  },
});
