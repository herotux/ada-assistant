"""Small, deterministic state decisions for the live audio capture loop."""


def capture_mode(command_listening: bool, tts_active: bool,
                 waiting_seconds: float, timeout: float) -> str:
    """Return mute, command, or wake capture mode.

    TTS always takes priority. A wake-only turn opens a bounded command window;
    once it expires, the microphone returns to lightweight wake-word detection.
    """
    if tts_active:
        return "mute"
    if command_listening and waiting_seconds < timeout:
        return "command"
    return "wake"


class WakeAudioBuffer:
    """Retain a wake-only utterance until the following command can be verified."""

    def __init__(self) -> None:
        self._wake_audio = b""

    def remember_wake(self, audio: bytes) -> None:
        self._wake_audio = bytes(audio)

    def combine_command(self, audio: bytes) -> bytes:
        combined = self._wake_audio + bytes(audio)
        self._wake_audio = b""
        return combined

    def clear(self) -> None:
        self._wake_audio = b""
