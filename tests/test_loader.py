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
        server.PromptServer = types.SimpleNamespace(instance=types.SimpleNamespace(routes=types.SimpleNamespace(post=lambda _: lambda func: func)))
        sys.modules["server"] = server
        aiohttp = types.ModuleType("aiohttp")
        aiohttp.web = types.SimpleNamespace(json_response=lambda data, status=200: (data, status))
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


if __name__ == "__main__":
    unittest.main()
