import hashlib
import io
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from linkdrop.setup_tools import SetupCancelled, install_tools


class Response(io.BytesIO):
    def __init__(self, value):
        super().__init__(value)
        self.headers = {"Content-Length": str(len(value))}


class SetupTests(unittest.TestCase):
    def test_setup_verifies_and_extracts_only_expected_binaries(self):
        exe = b"test-tool"
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("nested/tool.exe", exe)
            archive.writestr("../../unwanted.txt", "must not be extracted")
        zipped = output.getvalue()
        release = {"tag_name": "test", "assets": [{"name": "test.zip", "browser_download_url": "https://example.test/tool.zip",
                   "digest": "sha256:" + hashlib.sha256(zipped).hexdigest()}]}
        def fake_request(url):
            return Response(json.dumps(release).encode() if "/releases/latest" in url else zipped)
        with tempfile.TemporaryDirectory() as folder, patch("linkdrop.setup_tools.RELEASES", (("test/repo", lambda n: n == "test.zip", ("tool.exe",)),)), patch("linkdrop.setup_tools.request", fake_request):
            destination = Path(folder) / "tools"
            install_tools(destination, threading.Event(), lambda *args, **kwargs: None)
            self.assertEqual((destination / "tool.exe").read_bytes(), exe)
            self.assertFalse((Path(folder) / "unwanted.txt").exists())
            self.assertEqual(json.loads((destination / "versions.json").read_text())[0]["version"], "test")

    def test_checksum_failure_preserves_existing_tool(self):
        release = {"tag_name": "test", "assets": [{"name": "tool.exe", "browser_download_url": "https://example.test/tool.exe", "digest": "sha256:wrong"}]}
        def fake_request(url):
            return Response(json.dumps(release).encode() if "/releases/latest" in url else b"new")
        with tempfile.TemporaryDirectory() as folder, patch("linkdrop.setup_tools.RELEASES", (("test/repo", lambda n: True, ("tool.exe",)),)), patch("linkdrop.setup_tools.request", fake_request):
            destination = Path(folder)
            (destination / "tool.exe").write_bytes(b"old")
            with self.assertRaises(RuntimeError):
                install_tools(destination, threading.Event(), lambda *args, **kwargs: None)
            self.assertEqual((destination / "tool.exe").read_bytes(), b"old")
            self.assertEqual([p.name for p in destination.iterdir()], ["tool.exe"])

    def test_cancel_before_network_request(self):
        stop = threading.Event()
        stop.set()
        with tempfile.TemporaryDirectory() as folder, patch("linkdrop.setup_tools.request") as network:
            with self.assertRaises(SetupCancelled):
                install_tools(Path(folder), stop, lambda *args, **kwargs: None)
            network.assert_not_called()


if __name__ == "__main__":
    unittest.main()
