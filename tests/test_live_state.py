import unittest

from voice.live_state import WakeAudioBuffer, capture_mode, classify_utterance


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

    def test_wake_audio_is_combined_with_following_command_for_verification(self):
        audio = WakeAudioBuffer()
        audio.remember_wake(b"wake-audio")
        self.assertEqual(audio.combine_command(b"command-audio"),
                         b"wake-audiocommand-audio")

    def test_wake_audio_is_consumed_only_once(self):
        audio = WakeAudioBuffer()
        audio.remember_wake(b"wake")
        self.assertEqual(audio.combine_command(b"one"), b"wakeone")
        self.assertEqual(audio.combine_command(b"two"), b"two")

    def test_new_wake_replaces_stale_pending_audio(self):
        audio = WakeAudioBuffer()
        audio.remember_wake(b"old")
        audio.remember_wake(b"new")
        self.assertEqual(audio.combine_command(b"command"), b"newcommand")

    def test_clear_discards_pending_wake_audio(self):
        audio = WakeAudioBuffer()
        audio.remember_wake(b"wake")
        audio.clear()
        self.assertEqual(audio.combine_command(b"command"), b"command")


class UtteranceClassificationTests(unittest.TestCase):
    def test_persian_wake_only_transcript(self):
        self.assertEqual(classify_utterance("آدا", False), ("wake", ""))

    def test_persian_wake_plus_command_strips_only_leading_wake_word(self):
        self.assertEqual(classify_utterance("آدا آهنگ پخش کن", False),
                         ("wake", "آهنگ پخش کن"))

    def test_hey_jarvis_wake_only_transcript(self):
        self.assertEqual(classify_utterance("Hey Jarvis", False), ("wake", ""))

    def test_hey_jarvis_plus_command_strips_only_leading_wake_phrase(self):
        self.assertEqual(classify_utterance("Hey Jarvis play music", False),
                         ("wake", "play music"))

    def test_hey_jarvis_prefix_is_case_insensitive(self):
        self.assertEqual(classify_utterance("HEY JARVIS what time is it", False),
                         ("wake", "what time is it"))

    def test_wake_phrase_inside_command_is_not_treated_as_prefix(self):
        self.assertEqual(classify_utterance("play the Hey Jarvis recording", False),
                         ("command", "play the Hey Jarvis recording"))

    def test_detector_wake_with_empty_transcript(self):
        self.assertEqual(classify_utterance("", True), ("wake", ""))

    def test_detector_wake_with_unrelated_transcript_is_wake_only(self):
        self.assertEqual(classify_utterance("سلام", True), ("wake", ""))

    def test_detector_wake_does_not_treat_command_only_transcript_as_command(self):
        self.assertEqual(classify_utterance("ساعت چنده", True), ("wake", ""))

    def test_detector_wake_with_explicit_persian_wake_and_command_keeps_command(self):
        self.assertEqual(classify_utterance("آدا ساعت چنده", True),
                         ("wake", "ساعت چنده"))

    def test_regular_command(self):
        self.assertEqual(classify_utterance("آهنگ پخش کن", False),
                         ("command", "آهنگ پخش کن"))

    def test_empty_non_wake_transcript_is_ignored(self):
        self.assertEqual(classify_utterance("", False), ("empty", ""))


if __name__ == "__main__":
    unittest.main()
