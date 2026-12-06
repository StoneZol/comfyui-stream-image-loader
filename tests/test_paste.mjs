import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Script, createContext } from "node:vm";

const listeners = new Map();
const file = { type: "image/png", name: "clipboard.png" };
let enabled = false;
let created = 0;
let uploaded = 0;
let selected = [];
let extension;
const graph = { add: (node) => node, change: () => {} };
const app = {
  canvas: {
    graph,
    graph_mouse: [42, 84],
    selected_nodes: {},
    selectItems: (nodes) => { selected = nodes; },
  },
  extensionManager: { setting: { get: () => enabled } },
  registerExtension: (value) => { extension = value; },
};
const window = {
  LiteGraph: { createNode: (type) => {
    assert.equal(type, "StreamImageLoader");
    created += 1;
    return { type, _streamUpload: () => { uploaded += 1; } };
  } },
};
const document = { addEventListener: (name, callback) => listeners.set(name, callback) };
const path = new URL("../js/stream_image_loader.js", import.meta.url);
const source = readFileSync(path, "utf8").replace(/^import .*;\r?\n/gm, "");
new Script(source).runInContext(createContext({ app, window, document, Element: class {} }));
extension.setup();
const paste = listeners.get("paste");
assert.equal(extension.settings[0].defaultValue, false);
assert.deepEqual(Array.from(extension.settings[0].category), ["Stream Image Loader", "General"]);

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

console.log("Paste setting and selected-node behavior passed");
