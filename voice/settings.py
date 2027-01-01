"""Persistent, validated runtime settings shared by the dashboard and voice engine."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from threading import RLock
from typing import Any

CONFIG_DIR = Path(os.environ.get("ADA_CONFIG_DIR", Path.home() / ".config/ada"))
SETTINGS_FILE = CONFIG_DIR / "settings.json"
_LOCK = RLock()

DEFAULTS: dict[str, Any] = {
    "speaker_verification_enabled": True,
    "speaker_threshold": 0.60,
    "speaker_margin": 0.05,
    "wake_threshold": 0.80,
    "openwakeword_threshold": 0.50,
    "wake_timeout": 12,
    "tts_enabled": True,
    "tts_voice": "mana",
    "tts_speed": 1.0,
    "tts_pitch_shift": 0.0,
    "tts_pitch_range": 1.05,
    "tts_volume": 1.0,
    "tts_guard": 0.45,
    "tts_player": "mpv",
}

RANGES = {
    "speaker_threshold": (0.40, 0.90),
    "speaker_margin": (0.0, 0.20),
    "wake_threshold": (0.50, 0.98),
    "wake_timeout": (3, 30),
    "openwakeword_threshold": (0.10, 0.99),
    "tts_speed": (0.75, 1.35),
    "tts_pitch_shift": (-4.0, 4.0),
    "tts_pitch_range": (0.70, 1.50),
    "tts_volume": (0.20, 1.50),
    "tts_guard": (0.10, 2.0),
}


def _validate(data: dict[str, Any]) -> dict[str, Any]:
    result = dict(DEFAULTS)
    for key, value in data.items():
        if key not in DEFAULTS:
            continue
        if key in ("speaker_verification_enabled", "tts_enabled"):
            if isinstance(value, bool):
                result[key] = value
        elif key in ("tts_voice", "tts_player"):
            allowed = {"tts_voice": {"mana", "parisa"}, "tts_player": {"mpv", "pw-play"}}[key]
            if isinstance(value, str) and value in allowed:
                result[key] = value
        elif key in RANGES and isinstance(value, (int, float)) and not isinstance(value, bool):
            low, high = RANGES[key]
            number = float(value)
            if low <= number <= high:
                result[key] = int(number) if key == "wake_timeout" else number
    return result


def load_settings() -> dict[str, Any]:
    with _LOCK:
        try:
            raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return _validate(raw)
        except (OSError, ValueError, TypeError):
            pass
        return dict(DEFAULTS)


def save_settings(changes: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(changes, dict):
        raise ValueError("تنظیمات باید یک شیء معتبر باشد.")
    with _LOCK:
        current = load_settings()
        merged = dict(current)
        for key, value in changes.items():
            if key not in DEFAULTS:
                raise ValueError(f"تنظیم ناشناخته است: {key}")
            merged[key] = value
        validated = _validate(merged)
        # Reject invalid values rather than silently saving a different value.
        for key, value in changes.items():
            if validated[key] != value:
                raise ValueError(f"مقدار تنظیم «{key}» معتبر نیست.")
        CONFIG_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            CONFIG_DIR.chmod(0o700)
        except OSError:
            pass
        fd, name = tempfile.mkstemp(prefix="settings-", suffix=".tmp", dir=CONFIG_DIR)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(validated, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(name, 0o600)
            os.replace(name, SETTINGS_FILE)
            os.chmod(SETTINGS_FILE, 0o600)
        finally:
            try:
                os.unlink(name)
            except FileNotFoundError:
                pass
        return validated
