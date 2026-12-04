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
        self.app.phone.set(False)  # Protocol fixtures below are not actual media files.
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
        self.assertIn("Check the link", self.app.status.cget("text"))

    def test_audio_disables_video_quality(self):
        self.app.mode.set("audio")
        self.app.mode_changed()
        self.assertEqual(str(self.app.combo.cget("state")), "disabled")

    def test_missing_tools_offer_first_run_setup(self):
        self.app.tools = Path(self.temp.name) / "missing"
        self.app.check_components()
        self.assertEqual(self.app.download_button.cget("text"), "Prepare app")
        self.assertEqual(str(self.app.download_button.cget("state")), "normal")

    def test_real_subprocess_protocol_reaches_success_state(self):
        file = Path(self.temp.name) / "тестовый файл.mp4"
        file.write_bytes(b"fixture")
        script = "print('LINKDROP_PROGRESS:downloading|50|100|NA|1024|1'); print('LINKDROP_FILE:' + " + repr(json.dumps(str(file))) + ")"
        self.app.url.set("https://youtu.be/BaW_jenozKc")
        with patch.object(self.app, "check_components", return_value=True), patch("linkdrop.app.make_command", return_value=[sys.executable, "-c", script]):
            self.app.start_download()
        self.pump_until(lambda: not self.app.busy)
        self.assertIn("File saved", self.app.status.cget("text"))
        self.assertEqual(self.app.last_file, file)

    def test_cancel_stops_subprocess(self):
        self.app.url.set("https://youtu.be/BaW_jenozKc")
        with patch.object(self.app, "check_components", return_value=True), patch("linkdrop.app.make_command", return_value=[sys.executable, "-c", "import time; time.sleep(60)"]):
            self.app.start_download()
        self.pump_until(lambda: self.app.process is not None)
        self.app.cancel_download()
        self.pump_until(lambda: not self.app.busy)
        self.assertIn("cancelled", self.app.status.cget("text"))


    def switch_language(self, code):
        from linkdrop.i18n import LANGUAGES
        self.app.language_var.set(LANGUAGES[code])
        self.app.language_control.event_generate("<<ComboboxSelected>>")
        self.app.update()

    def test_default_language_is_english(self):
        self.assertEqual(self.app.language, "en")
        self.assertEqual(self.app.paste.cget("text"), "Paste")
        self.assertIn("video and audio", self.app.title())
        self.assertFalse(any("\u0400" <= char <= "\u04ff"
                             for widget in self.app.translated for char in widget.cget("text")))

    def test_switch_during_download_preserves_inputs_and_progress(self):
        self.app.url.set("https://youtu.be/BaW_jenozKc")
        self.app.mode.set("audio")
        self.app.quality.set("720p")
        self.app.mode_changed()
        folder = self.app.folder.get()
        self.app.set_busy(True)
        self.app.handle_line("LINKDROP_PROGRESS:downloading|50|100|NA|1048576|65")
        self.switch_language("ru")
        self.assertEqual(self.app.paste.cget("text"), "Вставить")
        self.assertEqual(self.app.status.cget("text"), self.app.t("downloading"))
        self.assertIn("МБ/с", self.app.detail.cget("text"))
        self.assertEqual(float(self.app.progress["value"]), 50)
        self.assertTrue(self.app.busy)
        self.assertFalse(self.app.cancelled.is_set())
        self.assertEqual(str(self.app.language_control.cget("state")), "readonly")
        self.assertEqual(str(self.app.download_button.cget("state")), "disabled")
        self.assertEqual(self.app.url.get(), "https://youtu.be/BaW_jenozKc")
        self.assertEqual(self.app.mode.get(), "audio")
        self.assertEqual(self.app.quality.get(), "720p")
        self.assertEqual(self.app.folder.get(), folder)
        self.switch_language("en")
        self.assertEqual(self.app.paste.cget("text"), "Paste")
        self.assertIn("MB/s", self.app.detail.cget("text"))
        self.assertEqual(str(self.app.combo.cget("state")), "disabled")
        self.app.set_busy(False)

    def test_language_persists_after_relaunch(self):
        from linkdrop.app import LinkDrop, settings_file
        self.switch_language("ru")
        self.assertEqual(json.loads(settings_file().read_text(encoding="utf-8"))["language"], "ru")
        self.app.destroy()
        self.app = LinkDrop()
        self.app.withdraw()
        self.app.update()
        self.assertEqual(self.app.language, "ru")
        self.assertEqual(self.app.paste.cget("text"), "Вставить")

    def test_legacy_folder_setting_keeps_folder_and_defaults_to_english(self):
        from linkdrop.app import LinkDrop, settings_file
        self.app.destroy()
        folder = str(Path(self.temp.name) / "old downloads")
        settings_file().write_text(json.dumps({"folder": folder}), encoding="utf-8")
        self.app = LinkDrop()
        self.app.withdraw()
        self.app.update()
        self.assertEqual(self.app.folder.get(), folder)
        self.assertEqual(self.app.language, "en")

    def test_validation_error_retranslates_when_language_changes(self):
        self.app.url.set("")
        self.app.start_download()
        self.assertEqual(self.app.detail.cget("text"), self.app.t("empty_url"))
        self.switch_language("ru")
        self.assertEqual(self.app.status.cget("text"), self.app.t("invalid_link"))
        self.assertEqual(self.app.detail.cget("text"), self.app.t("empty_url"))

    def test_setup_progress_retranslates_and_uses_current_language(self):
        self.app.set_busy(True)
        self.app.events.put(("setup_progress", ("setup_checking", {"repository": "test/repo"})))
        self.pump_until(lambda: "test/repo" in self.app.detail.cget("text"))
        self.switch_language("ru")
        self.assertEqual(self.app.detail.cget("text"), "Проверяем test/repo…")
        self.app.events.put(("setup_progress", ("setup_size", {"repository": "test/repo", "size": "5 / 10"})))
        self.pump_until(lambda: "5 / 10" in self.app.detail.cget("text"))
        self.switch_language("en")
        self.assertEqual(self.app.detail.cget("text"), "test/repo · 5 / 10 MB")
        self.app.set_busy(False)

    def test_open_log_window_updates_language(self):
        self.app.log.clear()
        self.app.show_log()
        self.switch_language("ru")
        self.assertEqual(self.app.log_window.title(), self.app.t("log_title"))
        self.assertEqual(self.app.log_text.get("1.0", "end-1c"), self.app.t("log_empty"))



    def test_inspection_populates_real_qualities_and_survives_language_switch(self):
        info = {"title": "Fixture video", "duration": 12, "formats": [
            {"vcodec": "h264", "width": 1080, "height": 1920},
            {"vcodec": "h264", "width": 720, "height": 1280}]}
        self.app.url.set("https://www.tiktok.com/@demo/video/1234567890123456789")
        with patch.object(self.app, "check_components", return_value=True), patch.object(
                self.app.runner, "capture", return_value=json.dumps(info)):
            self.app.inspect_link()
        self.pump_until(lambda: not self.app.busy)
        self.assertEqual(self.app.quality_values, ["best", "1080p", "720p"])
        self.app.quality_display.set("720p")
        self.app.quality_selected()
        self.switch_language("es")
        self.assertEqual(self.app.quality.get(), "720p")
        self.assertEqual(self.app.quality_display.get(), "720p")
        self.assertEqual(self.app.media_title.cget("text"), "Fixture video")
        self.app.url.set("https://www.instagram.com/reel/ABCde123456/")
        self.assertEqual(self.app.quality_values, ["best"])
        self.assertEqual(self.app.quality.get(), "best")

    def test_local_file_conversion_reports_saved_copy(self):
        source = Path(self.temp.name) / "original.mkv"
        source.write_bytes(b"original")
        output = Path(self.temp.name) / "original [phone].mp4"
        output.write_bytes(b"converted")
        self.app.show_page("convert")
        self.app.selected_file.set(str(source))
        with patch.object(self.app, "check_components", return_value=True), patch(
                "linkdrop.app.phone_convert", return_value=output):
            self.app.start_conversion()
        self.pump_until(lambda: not self.app.busy)
        self.assertEqual(self.app.last_file, output)
        self.assertEqual(source.read_bytes(), b"original")
        self.assertIn("File saved", self.app.status.cget("text"))

    def test_conversion_requires_a_file(self):
        self.app.show_page("convert")
        self.app.start_conversion()
        self.assertFalse(self.app.busy)
        self.assertEqual(self.app.status.cget("text"), self.app.t("file_required"))

    def test_every_language_switches_without_losing_page_or_inputs(self):
        from linkdrop.i18n import LANGUAGES
        self.app.url.set("https://youtu.be/BaW_jenozKc")
        self.app.phone.set(True)
        self.app.show_page("convert")
        for code in LANGUAGES:
            self.switch_language(code)
            self.assertEqual(self.app.page, "convert")
            self.assertEqual(self.app.page_heading.cget("text"), self.app.t("page_title_convert"))
            self.assertEqual(self.app.phone_check.cget("text"), self.app.t("phone"))
            self.assertEqual(self.app.language, code)
            self.assertTrue(self.app.phone.get())
            self.assertEqual(self.app.url.get(), "https://youtu.be/BaW_jenozKc")

    def test_controls_fit_the_minimum_window_in_every_language(self):
        from linkdrop.i18n import LANGUAGES
        self.app.geometry("1040x820")
        self.app.deiconify()
        for code in LANGUAGES:
            self.switch_language(code)
            for page in ("download", "convert"):
                self.app.show_page(page)
                self.app.update_idletasks()
                for widget in (self.app.page_heading, self.app.download_button, self.app.update_button,
                               self.app.log_button, self.app.language_control, self.app.detail):
                    with self.subTest(language=code, page=page, widget=str(widget)):
                        self.assertTrue(widget.winfo_ismapped())
                        self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(),
                                             self.app.winfo_rooty() + self.app.winfo_height())
                self.assertLessEqual(self.app.page_heading.winfo_reqwidth(), self.app.page_heading.winfo_width())


if __name__ == "__main__":
    unittest.main()
