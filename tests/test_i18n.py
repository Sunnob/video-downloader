import string
import unittest

from linkdrop.core import ValidationError, friendly_error, normalize_url
from linkdrop.i18n import LANGUAGES, MESSAGES, normalize_language, translate


class TranslationTests(unittest.TestCase):
    def test_languages_have_matching_messages_and_format_fields(self):
        formatter = string.Formatter()
        self.assertEqual(set(MESSAGES), set(LANGUAGES))
        for language, messages in MESSAGES.items():
            self.assertEqual(set(messages), set(MESSAGES["en"]))
            for key, text in messages.items():
                with self.subTest(language=language, key=key):
                    fields = {name for _, name, _, _ in formatter.parse(text) if name is not None}
                    english = {name for _, name, _, _ in formatter.parse(MESSAGES["en"][key]) if name is not None}
                    self.assertEqual(fields, english)
                    self.assertTrue(text)

    def test_invalid_saved_language_falls_back_to_english(self):
        for value in (None, "", "unknown", [], {}, 1):
            self.assertEqual(normalize_language(value), "en")
        self.assertEqual(normalize_language("ru"), "ru")

    def test_errors_default_to_english_and_can_use_russian(self):
        self.assertIn("internet", friendly_error("connection timed out"))
        self.assertIn("интернет", friendly_error("connection timed out", "ru"))
        with self.assertRaises(ValidationError) as caught:
            normalize_url("")
        self.assertEqual(caught.exception.message_key, "empty_url")
        self.assertEqual(str(caught.exception), translate("en", "empty_url"))


if __name__ == "__main__":
    unittest.main()
