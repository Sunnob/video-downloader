import unittest
from pathlib import Path

from linkdrop.core import friendly_error, make_command, normalize_url, parse_json_event, parse_progress


class UrlTests(unittest.TestCase):
    def test_supported_urls_normalize_to_one_video(self):
        expected = "https://www.youtube.com/watch?v=BaW_jenozKc"
        for value in (
            "https://www.youtube.com/watch?v=BaW_jenozKc&list=anything",
            " youtu.be/BaW_jenozKc?t=1 ",
            "https://m.youtube.com/shorts/BaW_jenozKc",
            "https://youtube.com/live/BaW_jenozKc",
            "https://music.youtube.com/watch?v=BaW_jenozKc",
        ):
            with self.subTest(value=value):
                self.assertEqual(normalize_url(value), expected)

    def test_rejects_bad_hosts_credentials_playlists_and_injection(self):
        for value in ("", "file:///C:/Windows", "https://youtube.com.evil.example/watch?v=BaW_jenozKc",
                      "https://youtube.com@evil.example/watch?v=BaW_jenozKc",
                      "https://evil@youtube.com/watch?v=BaW_jenozKc",
                      "https://youtube.com:444/watch?v=BaW_jenozKc",
                      "https://youtube.com/playlist?list=x", "https://youtu.be/invalid",
                      "https://youtu.be/BaW_jenozKc/extra", "--exec calc.exe",
                      "https://youtu.be/BaW_jenozKc\n--exec calc.exe"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_url(value)


class CommandTests(unittest.TestCase):
    def command(self, mode="video", quality="1080p"):
        return make_command(Path("tools with spaces"), "https://youtu.be/BaW_jenozKc", Path("downloads & music"), mode, quality)

    def test_video_quality_and_complete_audio_video_selection(self):
        command = self.command(quality="720p")
        self.assertIn("bv*+ba/b", command)
        self.assertIn("res:720,vcodec:h264,acodec:aac", command)
        self.assertIn("--format-sort-force", command)
        self.assertEqual(command[-2], "--")
        self.assertIn("--ignore-config", command)
        self.assertIn("--no-overwrites", command)
        self.assertNotIn("--exec", command)

    def test_audio_uses_conversion(self):
        command = self.command(mode="audio")
        self.assertIn("--extract-audio", command)
        self.assertEqual(command[command.index("--audio-format") + 1], "mp3")

    def test_paths_stay_single_arguments(self):
        command = self.command()
        self.assertEqual(command[0], str(Path("tools with spaces") / "yt-dlp.exe"))
        self.assertEqual(command[command.index("--paths") + 1], str(Path("downloads & music").resolve()))

    def test_invalid_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            self.command(mode="shell")


class ProgressTests(unittest.TestCase):
    def test_known_size(self):
        result = parse_progress("LINKDROP_PROGRESS:downloading|50|100|NA|1048576|5")
        self.assertEqual(result["percent"], 50)
        self.assertEqual(result["speed"], 1048576)

    def test_unknown_size_is_indeterminate(self):
        self.assertIsNone(parse_progress("LINKDROP_PROGRESS:downloading|50|NA|NA|NA|NA")["percent"])

    def test_uses_estimated_size_and_clamps_percent(self):
        self.assertEqual(parse_progress("LINKDROP_PROGRESS:downloading|200|NA|100|1|0")["percent"], 100)

    def test_invalid_or_nonfinite_numbers_do_not_crash(self):
        self.assertIsNone(parse_progress("LINKDROP_PROGRESS:downloading|nan|inf|NA|bad|-1")["percent"])
        self.assertIsNone(parse_progress("ordinary log line"))
        self.assertIsNone(parse_progress("LINKDROP_PROGRESS:broken"))

    def test_filenames_are_parsed_as_json_without_executing_them(self):
        self.assertEqual(parse_json_event('FILE:"C:\\\\Downloads\\\\test.mp3"', "FILE:"), "C:\\Downloads\\test.mp3")
        self.assertIsNone(parse_json_event("FILE:{oops", "FILE:"))

    def test_network_and_auth_errors_are_actionable(self):
        self.assertIn("интернет", friendly_error("connection timed out", "ru"))
        self.assertIn("ограничил", friendly_error("Sign in to confirm you're not a bot", "ru"))


if __name__ == "__main__":
    unittest.main()
