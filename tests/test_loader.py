import importlib
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path

from PIL import Image


class LoaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        folder_paths = types.ModuleType("folder_paths")
        folder_paths.get_input_directory = lambda: cls.temp.name
        sys.modules["folder_paths"] = folder_paths
        server = types.ModuleType("server")
        routes = types.SimpleNamespace(
            post=lambda _: lambda func: func,
            get=lambda _: lambda func: func,
        )
        server.PromptServer = types.SimpleNamespace(instance=types.SimpleNamespace(routes=routes))
        sys.modules["server"] = server
        aiohttp = types.ModuleType("aiohttp")
        aiohttp.web = types.SimpleNamespace(
            json_response=lambda data, status=200: (data, status),
            Response=lambda **kwargs: kwargs,
        )
        sys.modules["aiohttp"] = aiohttp
        root = Path(__file__).resolve().parents[1]
        package = types.ModuleType("stream_image_loader")
        package.__path__ = [str(root)]
        sys.modules["stream_image_loader"] = package
        cls.routes = importlib.import_module("stream_image_loader.routes")
        cls.store = importlib.import_module("stream_image_loader.store")
        cls.nodes = importlib.import_module("stream_image_loader.nodes")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def image_bytes(self):
        output = io.BytesIO()
        Image.new("RGBA", (4, 3), (255, 0, 0, 128)).save(output, format="PNG")
        return output.getvalue()

    def test_memory_load_does_not_write_input(self):
        data = self.image_bytes()
        before = set(Path(self.temp.name).rglob("*"))
        ref = "memory:" + self.store.put(data)
        image, mask, _ = self.nodes.StreamImageLoader().load_image(True, "", ref)
        self.assertEqual(tuple(image.shape), (1, 3, 4, 3))
        self.assertEqual(tuple(mask.shape), (1, 3, 4))
        self.assertAlmostEqual(mask[0, 0, 0].item(), 1 - 128 / 255, places=5)
        self.assertEqual(set(Path(self.temp.name).rglob("*")), before)

    def test_source_metadata_in_both_modes(self):
        from PIL.PngImagePlugin import PngInfo
        info = PngInfo()
        info.add_text("prompt", '{"7":{"inputs":{"seed":123}}}')
        info.add_itxt("workflow", '{"nodes":[{"id":7}]}')
        info.add_text("parameters", "original prompt, steps: 25")
        buf = io.BytesIO()
        Image.new("RGB", (4, 3)).save(buf, "PNG", pnginfo=info)
        data = buf.getvalue()
        saved = self.routes._save(data, "meta.png", "meta/{stem}")
        for ref in ("memory:" + self.store.put(data), "file:" + saved):
            _, _, meta = self.nodes.StreamImageLoader().load_image(ref.startswith("memory:"), "", ref)
            self.assertEqual(meta["prompt"], '{"7":{"inputs":{"seed":123}}}')
            self.assertEqual(meta["workflow"], '{"nodes":[{"id":7}]}')
            self.assertEqual(meta["parameters"], "original prompt, steps: 25")

    def test_exif_and_invalid_prompt(self):
        exif = Image.Exif()
        exif[0x0110] = "prompt:broken"
        exif[0x010F] = 'workflow:{"nodes":[]}'
        buf = io.BytesIO()
        Image.new("RGB", (4, 3)).save(buf, "JPEG", exif=exif)
        ref = "memory:" + self.store.put(buf.getvalue())
        _, _, meta = self.nodes.StreamImageLoader().load_image(True, "", ref)
        self.assertEqual(meta, {})
        buf = io.BytesIO()
        Image.new("RGB", (4, 3)).save(buf, "WEBP", exif=exif)
        ref = "memory:" + self.store.put(buf.getvalue())
        _, _, meta = self.nodes.StreamImageLoader().load_image(True, "", ref)
        self.assertEqual(meta, {"prompt": "broken", "workflow": '{"nodes":[]}'})

    def test_saved_names_are_unique_and_reusable(self):
        data = self.image_bytes()
        first = self.routes._save(data, "photo.png", "edits/{stem}_{counter}")
        second = self.routes._save(data, "photo.png", "edits/{stem}_{counter}")
        self.assertNotEqual(first, second)
        self.assertEqual((Path(self.temp.name) / first).read_bytes(), data)
        image, _, _ = self.nodes.StreamImageLoader().load_image(False, "", "file:" + first)
        self.assertEqual(tuple(image.shape), (1, 3, 4, 3))

    def test_saved_path_cannot_escape_input(self):
        result = self.nodes.StreamImageLoader.VALIDATE_INPUTS(False, "", "file:../outside.png")
        self.assertEqual(result, "Invalid saved image path")

    def test_open_folder_targets_saved_subfolder_or_input_root(self):
        root = Path(self.temp.name).resolve()
        relative = self.routes._save(self.image_bytes(), "folder.png", "open-target/{stem}")
        self.assertEqual(self.routes._folder_for_ref("file:" + relative), root / "open-target")
        self.assertEqual(self.routes._folder_for_ref("memory:unused"), root)
        self.assertEqual(self.routes._folder_for_ref(""), root)
        with self.assertRaises(ValueError):
            self.routes._folder_for_ref("file:../outside.png")

    def test_preview_serves_memory_and_saved_images(self):
        data = self.image_bytes()
        memory_ref = "memory:" + self.store.put(data)
        saved_ref = "file:" + self.routes._save(data, "preview.png", "previews/{stem}")
        def finish(coroutine):
            try:
                coroutine.send(None)
            except StopIteration as result:
                return result.value
            self.fail("Preview handler unexpectedly yielded")

        for ref in (memory_ref, saved_ref):
            request = types.SimpleNamespace(query={"ref": ref})
            response = finish(self.routes.preview(request))
            self.assertEqual(response["body"], data)
            self.assertEqual(response["content_type"], "image/png")
        invalid = finish(self.routes.preview(types.SimpleNamespace(query={"ref": "file:../escape.png"})))
        self.assertEqual(invalid["status"], 404)

        for channel in ("rgb", "a"):
            request = types.SimpleNamespace(query={"ref": memory_ref, "channel": channel})
            response = finish(self.routes.preview(request))
            with Image.open(io.BytesIO(response["body"])) as image:
                self.assertEqual(image.size, (4, 3))
                if channel == "rgb":
                    self.assertEqual(image.mode, "RGB")
                else:
                    self.assertEqual(image.getchannel("A").getpixel((0, 0)), 128)

    def test_mask_editor_result_loads_from_clipspace(self):
        original = io.BytesIO()
        Image.new("RGB", (4, 3), (255, 0, 0)).save(original, format="PNG")
        original_ref = "memory:" + self.store.put(original.getvalue())
        relative = "clipspace-painted-masked-123.png"
        (Path(self.temp.name) / relative).write_bytes(self.image_bytes())
        annotated = relative + " [input]"
        self.assertEqual(self.nodes.StreamImageLoader.IS_CHANGED(True, "", original_ref, annotated), "file:" + relative)
        self.assertTrue(self.nodes.StreamImageLoader.VALIDATE_INPUTS(False, "", original_ref, annotated))
        image, mask, _ = self.nodes.StreamImageLoader().load_image(False, "", original_ref, annotated)
        self.assertEqual(tuple(image.shape), (1, 3, 4, 3))
        self.assertAlmostEqual(mask[0, 0, 0].item(), 1 - 128 / 255, places=5)
        self.assertAlmostEqual(image[0, 0, 0, 0].item(), 1.0, places=5)

        nested = self.routes._save(self.image_bytes(), relative, "clipspace/{name}")
        _, nested_mask, _ = self.nodes.StreamImageLoader().load_image(False, "", original_ref, nested)
        self.assertAlmostEqual(nested_mask[0, 0, 0].item(), 1 - 128 / 255, places=5)

    def test_mask_editor_adoption_and_cleanup(self):
        root = Path(self.temp.name)
        names = [f"clipspace-{layer}-456.png" for layer in ("mask", "paint", "painted", "painted-masked")]
        for name in names:
            (root / name).write_bytes(self.image_bytes())
        unrelated = root / "clipspace-mask-789.png"
        unrelated.write_bytes(self.image_bytes())

        class Request:
            async def json(self):
                return {"image": names[-1]}

        def finish(coroutine):
            try:
                coroutine.send(None)
            except StopIteration as result:
                return result.value
            self.fail("MaskEditor route unexpectedly yielded")

        response, status = finish(self.routes.adopt_mask(Request()))
        self.assertEqual(status, 200)
        ref = response["ref"]
        self.assertTrue(ref.startswith("memory:"))
        self.assertEqual(self.nodes.StreamImageLoader.IS_CHANGED(True, "", ref, names[-1] + " [input]"), ref)
        image, mask, _ = self.nodes.StreamImageLoader().load_image(True, "", ref, names[-1] + " [input]")
        self.assertEqual(tuple(image.shape), (1, 3, 4, 3))
        self.assertAlmostEqual(mask[0, 0, 0].item(), 1 - 128 / 255, places=5)

        response, status = finish(self.routes.release_mask(Request()))
        self.assertEqual(status, 200)
        self.assertEqual(response["deleted"], 4)
        self.assertTrue(all(not (root / name).exists() for name in names))
        self.assertTrue(unrelated.exists())
        _, mask, _ = self.nodes.StreamImageLoader().load_image(True, "", ref, "")
        self.assertAlmostEqual(mask[0, 0, 0].item(), 1 - 128 / 255, places=5)

        class InvalidRequest:
            async def json(self):
                return {"image": "../clipspace-painted-masked-789.png"}

        response, status = finish(self.routes.release_mask(InvalidRequest()))
        self.assertEqual(status, 400)
        self.assertTrue(unrelated.exists())

    def test_saved_upload_registers_input_asset(self):
        data = self.image_bytes()
        calls = []
        instance = sys.modules["server"].PromptServer.instance
        instance.asset_manager = types.SimpleNamespace(register_upload=lambda **kwargs: calls.append(kwargs))

        class Part:
            def __init__(self, name, value):
                self.name = name
                self.filename = "clipboard.png" if name == "image" else None
                self.value = value
                self.sent = False

            async def read_chunk(self):
                if self.sent:
                    return b""
                self.sent = True
                return self.value

            async def text(self):
                return self.value

        class Reader:
            async def __aiter__(self):
                for part in (Part("image", data), Part("save", "true"), Part("pattern", "assets/{stem}")):
                    yield part

        class Request:
            async def multipart(self):
                return Reader()

        coroutine = self.routes.upload(Request())
        try:
            coroutine.send(None)
        except StopIteration as result:
            response, status = result.value
        finally:
            del instance.asset_manager
        self.assertEqual(status, 200)
        self.assertTrue(response["ref"].startswith("file:assets/"))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["upload_type"], "input")
        self.assertEqual(calls[0]["subfolder"], "assets")
        self.assertEqual(Path(calls[0]["abs_path"]).read_bytes(), data)


if __name__ == "__main__":
    unittest.main()
