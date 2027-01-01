import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from voice import settings


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config_dir = Path(self.temp.name)
        self.settings_file = self.config_dir / "settings.json"
        self.dir_patch = patch.object(settings, "CONFIG_DIR", self.config_dir)
        self.file_patch = patch.object(settings, "SETTINGS_FILE", self.settings_file)
        self.dir_patch.start()
        self.file_patch.start()
        self.addCleanup(self.dir_patch.stop)
        self.addCleanup(self.file_patch.stop)

    def test_missing_file_returns_defaults(self):
        values = settings.load_settings()
        self.assertTrue(values["speaker_verification_enabled"])
        self.assertEqual(values["tts_voice"], "mana")
        self.assertEqual(values["wake_timeout"], 12)

    def test_save_and_reload(self):
        saved = settings.save_settings({
            "speaker_verification_enabled": False,
            "tts_voice": "parisa",
            "tts_speed": 1.2,
            "wake_timeout": 18,
        })
        self.assertFalse(saved["speaker_verification_enabled"])
        self.assertEqual(settings.load_settings(), saved)
        self.assertTrue(self.settings_file.is_file())

    def test_reject_unknown_key(self):
        with self.assertRaises(ValueError):
            settings.save_settings({"arbitrary_shell_command": "whoami"})
        self.assertFalse(self.settings_file.exists())

    def test_reject_out_of_range_value(self):
        with self.assertRaises(ValueError):
            settings.save_settings({"tts_volume": 9.0})
        self.assertFalse(self.settings_file.exists())

    def test_reject_wrong_boolean_type(self):
        with self.assertRaises(ValueError):
            settings.save_settings({"tts_enabled": "false"})


if __name__ == "__main__":
    unittest.main()
