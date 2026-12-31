import unittest

from voice.live_state import capture_mode


class LiveCaptureModeTests(unittest.TestCase):
    def test_tts_always_mutes_microphone(self):
        self.assertEqual(capture_mode(True, True, 0.0, 12.0), "mute")

    def test_wake_acknowledgement_opens_command_capture(self):
        self.assertEqual(capture_mode(True, False, 0.0, 12.0), "command")
        self.assertEqual(capture_mode(True, False, 11.9, 12.0), "command")

    def test_command_window_expires_back_to_wake_detection(self):
        self.assertEqual(capture_mode(True, False, 12.0, 12.0), "wake")

    def test_idle_state_uses_wake_detection(self):
        self.assertEqual(capture_mode(False, False, 0.0, 12.0), "wake")


if __name__ == "__main__":
    unittest.main()
