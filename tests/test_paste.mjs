import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Script, createContext } from "node:vm";

const listeners = new Map();
const file = { type: "image/png", name: "clipboard.png" };
let enabled = false;
let dropEnabled = false;
let hasWorkflowMetadata = false;
let nativeWorkflowDrops = 0;
let created = 0;
let uploaded = 0;
let lastUploadedFile;
let assetFetches = 0;
let lastInspectedFile;
let selected = [];
let extension;
let hoveredNode = null;
const canvasTarget = {};
let dragLeaves = 0;
const domNodeElement = { getAttribute: () => "1", dispatchEvent: (event) => { assert.equal(event.type, "dragleave"); dragLeaves += 1; } };
const domTarget = { closest: (selector) => selector === "[data-node-id]" ? domNodeElement : null };
const graph = { _nodes: [], add: (node) => node, change: () => {}, getNodeOnPos: () => hoveredNode };
let redraws = 0;
const app = {
  canvasContainer: { contains: (target) => target === canvasTarget || target === domTarget },
  canvas: {
    graph,
    graph_mouse: [42, 84],
    selected_nodes: {},
    selectItems: (nodes) => { selected = nodes; },
    adjustMouseEvent: (event) => { event.canvasX = event.x; event.canvasY = event.y; },
    setDirty: () => { redraws += 1; },
  },
  extensionManager: { setting: { get: (id) => id.endsWith("ReplaceDroppedImages") ? dropEnabled : enabled } },
  handleFile: async (_file, source) => { assert.equal(source, "file_drop"); nativeWorkflowDrops += 1; },
  registerExtension: (value) => { extension = value; },
};
const window = {
  LiteGraph: { createNode: (type) => {
    assert.equal(type, "StreamImageLoader");
    created += 1;
    return { type, _streamUpload: (image) => { uploaded += 1; lastUploadedFile = image; } };
  } },
  location: { href: "http://localhost:8188/" },
};
const document = { addEventListener: (name, callback) => listeners.set(name, callback) };
const path = new URL("../js/stream_image_loader.js", import.meta.url);
const source = readFileSync(path, "utf8").replace(/^import .*;\r?\n/gm, "");
new Script(source).runInContext(createContext({
  app, window, document, Element: class {}, Event: class { constructor(type) { this.type = type; } }, URL,
  File: class { constructor(_parts, name, options) { this.name = name; this.type = options.type; } },
  fetch: async (url) => {
    assetFetches += 1;
    assert.equal(url.searchParams.get("preview"), null);
    return { ok: true, blob: async () => ({ type: "image/png" }) };
  },
  getWorkflowDataFromFile: async (image) => {
    lastInspectedFile = image;
    return hasWorkflowMetadata ? { workflow: {} } : null;
  },
}));
extension.setup();
const paste = listeners.get("paste");
assert.equal(extension.settings[0].defaultValue, false);
assert.deepEqual(Array.from(extension.settings[0].category), ["Stream Image Loader", "General", "Paste"]);
assert.equal(extension.settings[1].defaultValue, false);
assert.deepEqual(Array.from(extension.settings[1].category), ["Stream Image Loader", "General", "Drop"]);

function event() {
  return {
    target: null,
    clipboardData: { files: [file] },
    prevented: false,
    stopped: false,
    preventDefault() { this.prevented = true; },
    stopImmediatePropagation() { this.stopped = true; },
  };
}

let input = event();
paste(input);
assert.equal(created, 0);
assert.equal(input.prevented, false);

enabled = true;
input = event();
paste(input);
assert.equal(created, 1);
assert.equal(uploaded, 1);
assert.deepEqual(Array.from(selected[0].pos), [42, 84]);
assert.equal(input.prevented, true);
assert.equal(input.stopped, true);

app.canvas.selected_nodes = { 1: { type: "LoadImage", pasteFile: () => {} } };
input = event();
paste(input);
assert.equal(created, 1);
assert.equal(input.prevented, false);

app.canvas.selected_nodes = { 2: { type: "StreamImageLoader", _streamUpload: () => { uploaded += 1; } } };
input = event();
paste(input);
assert.equal(created, 1);
assert.equal(uploaded, 2);
assert.equal(input.prevented, true);

function dropEvent({ files = [file], altKey = false, target = canvasTarget, assetUrl = null, assetInfo = null } = {}) {
  return {
    target,
    x: 120,
    y: 180,
    altKey,
    dataTransfer: {
      files, items: [], types: assetUrl ? ["Files", "application/x-comfy-asset-info", "text/uri-list"] : ["Files"],
      getData: (type) => type === "text/uri-list" ? assetUrl : type === "application/x-comfy-asset-info" ? JSON.stringify(assetInfo) : "",
    },
    defaultPrevented: false,
    stopped: false,
    preventDefault() { this.defaultPrevented = true; },
    stopImmediatePropagation() { this.stopped = true; },
  };
}

const drop = listeners.get("drop");
let dragged = dropEvent();
await drop(dragged);
assert.equal(created, 1);
assert.equal(dragged.defaultPrevented, false);

dropEnabled = true;
dragged = dropEvent();
await drop(dragged);
assert.equal(created, 2);
assert.equal(uploaded, 3);
assert.deepEqual(Array.from(selected[0].pos), [120, 180]);
assert.equal(dragged.defaultPrevented, true);
assert.equal(dragged.stopped, false);

hasWorkflowMetadata = true;
dragged = dropEvent();
await drop(dragged);
assert.equal(created, 2);
assert.equal(nativeWorkflowDrops, 1);
assert.equal(dragged.defaultPrevented, true);
hasWorkflowMetadata = false;

hoveredNode = { id: 1, type: "StreamImageLoader", _streamUpload: () => { uploaded += 1; } };
graph._nodes = [hoveredNode];
dropEnabled = false;
dragged = dropEvent();
await drop(dragged);
assert.equal(created, 2);
assert.equal(uploaded, 3);
assert.equal(dragged.defaultPrevented, false);
app.dragOverNode = hoveredNode;
dragged = dropEvent({ target: domTarget });
await drop(dragged);
assert.equal(uploaded, 4);
assert.equal(dragged.defaultPrevented, true);
assert.equal(dragged.stopped, false);
assert.equal(app.dragOverNode, null);
assert.equal(redraws, 1);
assert.equal(dragLeaves, 1);

hoveredNode = { type: "LoadImage" };
dropEnabled = true;
dragged = dropEvent();
await drop(dragged);
assert.equal(created, 2);
assert.equal(dragged.defaultPrevented, false);

hoveredNode = null;
for (const options of [{ altKey: true }, { files: [file, file] }, { target: {} }]) {
  dragged = dropEvent(options);
  await drop(dragged);
  assert.equal(created, 2);
  assert.equal(dragged.defaultPrevented, false);
}

const assetUrl = "/view?filename=folder%2Foriginal.png&type=input&preview=webp";
const synthesizedPreview = { type: "image/webp", name: "browser-preview.webp" };
dropEnabled = true;
hasWorkflowMetadata = true;
dragged = dropEvent({ files: [synthesizedPreview], assetUrl });
await drop(dragged);
assert.equal(created, 2);
assert.equal(uploaded, 4);
assert.equal(nativeWorkflowDrops, 2);
assert.equal(assetFetches, 1);
assert.equal(dragged.defaultPrevented, true);

// The Assets API serves the original image at an extensionless content URL.
dragged = dropEvent({ files: [], assetUrl: "/assets/asset-id/content", assetInfo: { filename: "generated.png" } });
await drop(dragged);
assert.equal(created, 2);
assert.equal(nativeWorkflowDrops, 3);
assert.equal(assetFetches, 2);
assert.equal(lastInspectedFile.name, "generated.png");
assert.equal(lastInspectedFile.type, "image/png");
assert.equal(dragged.defaultPrevented, true);

hoveredNode = { type: "StreamImageLoader", _streamUpload: (image) => { uploaded += 1; lastUploadedFile = image; } };
hoveredNode.id = 1;
graph._nodes = [hoveredNode];
dropEnabled = false;
dragged = dropEvent({ files: [], assetUrl, target: domTarget });
await drop(dragged);
assert.equal(created, 2);
assert.equal(uploaded, 5);
assert.equal(lastUploadedFile.name, "original.png");
assert.equal(assetFetches, 3);
assert.equal(nativeWorkflowDrops, 3);
assert.equal(dragLeaves, 2);
hasWorkflowMetadata = false;

hoveredNode = null;
dropEnabled = true;
dragged = dropEvent({ files: [], assetUrl });
await drop(dragged);
assert.equal(created, 3);
assert.equal(uploaded, 6);
assert.equal(lastUploadedFile.name, "original.png");
assert.equal(assetFetches, 4);
assert.equal(nativeWorkflowDrops, 3);

dropEnabled = false;
dragged = dropEvent({ files: [], assetUrl });
await drop(dragged);
assert.equal(created, 3);
assert.equal(assetFetches, 4);
assert.equal(dragged.defaultPrevented, false);

console.log("Paste and drop behavior passed");
