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


def classify_utterance(command: str, wake_detected: bool = False) -> tuple[str, str]:
    """Classify a transcript and remove a recognized leading wake phrase.

    Returns (kind, command), where kind is 'wake', 'command', or 'empty'.
    """
    import re

    value = command.strip()
    match = re.match(r"^(?:آدا|آداب|hey\s+jarvis)(?=\s|$)", value, re.IGNORECASE)
    if match is not None:
        return "wake", value[match.end():].strip()
    if wake_detected:
        # The acoustic detector already confirmed the wake word, but ASR may
        # hallucinate unrelated words from the same audio window. Only an
        # explicit leading wake phrase may carry a command in this turn.
        return "wake", ""
    if value:
        return "command", value
    return "empty", ""
