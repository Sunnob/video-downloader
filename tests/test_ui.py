"""Optional application integration tests using Tk, without OS input automation."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(os.environ.get("LINKDROP_UI_TEST") == "1", "Set LINKDROP_UI_TEST=1 on Windows with Tk")
class AppTests(unittest.TestCase):
    def setUp(self):
        from linkdrop.app import LinkDrop
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"LINKDROP_DATA_DIR": self.temp.name, "LINKDROP_DOWNLOAD_DIR": self.temp.name})
        self.env.start()
        self.app = LinkDrop()
        self.app.withdraw()
        self.app.update()

    def tearDown(self):
        if self.app.busy:
            self.app.cancel_download()
        if self.app.worker_thread:
            self.app.worker_thread.join(timeout=12)
        self.app.destroy()
        self.env.stop()
        self.temp.cleanup()

    def pump_until(self, predicate, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.update()
            if predicate():
                return
            time.sleep(0.02)
        self.fail("Timed out waiting for application state")

    def test_invalid_link_is_shown_without_starting_worker(self):
        self.app.url.set("not a youtube link")
        self.app.start_download()
        self.assertFalse(self.app.busy)
        self.assertIn("Проверь ссылку", self.app.status.cget("text"))

    def test_audio_disables_video_quality(self):
        self.app.mode.set("audio")
        self.app.mode_changed()
        self.assertEqual(str(self.app.combo.cget("state")), "disabled")

    def test_missing_tools_offer_first_run_setup(self):
        self.app.tools = Path(self.temp.name) / "missing"
        self.app.check_components()
        self.assertEqual(self.app.download_button.cget("text"), "Подготовить приложение")
        self.assertEqual(str(self.app.download_button.cget("state")), "normal")

    def test_real_subprocess_protocol_reaches_success_state(self):
        file = Path(self.temp.name) / "тестовый файл.mp4"
        file.write_bytes(b"fixture")
        script = "print('LINKDROP_PROGRESS:downloading|50|100|NA|1024|1'); print('LINKDROP_FILE:' + " + repr(json.dumps(str(file))) + ")"
        self.app.url.set("https://youtu.be/BaW_jenozKc")
        with patch.object(self.app, "check_components", return_value=True), patch("linkdrop.app.make_command", return_value=[sys.executable, "-c", script]):
            self.app.start_download()
        self.pump_until(lambda: not self.app.busy)
        self.assertIn("Файл сохранён", self.app.status.cget("text"))
        self.assertEqual(self.app.last_file, file)

    def test_cancel_stops_subprocess(self):
        self.app.url.set("https://youtu.be/BaW_jenozKc")
        with patch.object(self.app, "check_components", return_value=True), patch("linkdrop.app.make_command", return_value=[sys.executable, "-c", "import time; time.sleep(60)"]):
            self.app.start_download()
        self.pump_until(lambda: self.app.process is not None)
        self.app.cancel_download()
        self.pump_until(lambda: not self.app.busy)
        self.assertIn("отменена", self.app.status.cget("text"))


if __name__ == "__main__":
    unittest.main()
