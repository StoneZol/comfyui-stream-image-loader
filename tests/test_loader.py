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
        ref = "memory:" + self.store.put(data)
        image, mask = self.nodes.StreamImageLoader().load_image(True, "", ref)
        self.assertEqual(tuple(image.shape), (1, 3, 4, 3))
        self.assertEqual(tuple(mask.shape), (1, 3, 4))
        self.assertAlmostEqual(mask[0, 0, 0].item(), 1 - 128 / 255, places=5)
        self.assertEqual(list(Path(self.temp.name).rglob("*")), [])

    def test_saved_names_are_unique_and_reusable(self):
        data = self.image_bytes()
        first = self.routes._save(data, "photo.png", "edits/{stem}_{counter}")
        second = self.routes._save(data, "photo.png", "edits/{stem}_{counter}")
        self.assertNotEqual(first, second)
        self.assertEqual((Path(self.temp.name) / first).read_bytes(), data)
        image, _ = self.nodes.StreamImageLoader().load_image(False, "", "file:" + first)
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
