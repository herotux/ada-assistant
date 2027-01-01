"""Optional OpenWakeWord streaming backend for ADA.

A custom Persian ONNX model must be trained separately and installed at the
default model path. The legacy detector remains the fallback until then.
"""
from __future__ import annotations

import os
import time
from collections import deque
from pathlib import Path

import numpy as np

RATE = 16000
FRAME_SAMPLES = 1280  # openWakeWord expects 80 ms frames at 16 kHz
FRAME_BYTES = FRAME_SAMPLES * 2
STATE_DIR = Path(
    os.environ.get("ADA_STATE_DIR", Path.home() / ".local/state/ada")
) / "wakeword"
DEFAULT_MODEL = STATE_DIR / "models" / "ada.onnx"


def default_model_path() -> Path:
    configured = os.environ.get("ADA_OPENWAKEWORD_MODEL")
    return Path(configured).expanduser() if configured else DEFAULT_MODEL


def float32_to_pcm16(audio: bytes) -> np.ndarray:
    samples = np.frombuffer(audio, dtype="<f4")
    if samples.size == 0:
        return np.empty(0, dtype="<i2")
    clipped = np.clip(samples, -1.0, 1.0)
    return np.rint(clipped * 32767.0).astype("<i2")


class OpenWakeWordDetector:
    """80 ms streaming adapter with a small temporal confirmation gate."""

    def __init__(self, model_path: str | Path | None = None,
                 threshold: float = 0.50):
        self.model_path = Path(model_path or default_model_path()).expanduser()
        if not self.model_path.is_file():
            raise FileNotFoundError(f"مدل OpenWakeWord پیدا نشد: {self.model_path}")
        if not 0.10 <= float(threshold) <= 0.99:
            raise ValueError("آستانهٔ OpenWakeWord باید بین ۰٫۱۰ تا ۰٫۹۹ باشد.")
        try:
            from openwakeword.model import Model
        except ImportError as exc:
            raise RuntimeError(
                "کتابخانهٔ openwakeword نصب نیست؛ راهنمای voice/OPENWAKEWORD.md را ببین."
            ) from exc

        self.threshold = float(threshold)
        self.model = Model(
            wakeword_models=[str(self.model_path)],
            inference_framework="onnx",
        )
        self.pending = bytearray()
        self.confirmations: deque[bool] = deque(maxlen=3)
        self.audio_history: deque[bytes] = deque(maxlen=1)  # compatibility with ADA
        self.cooldown_until = 0.0
        self.debug = os.environ.get("ADA_WAKE_DEBUG", "0") == "1"
        self.last_debug_at = 0.0
        self.last_score = 0.0

    def reset(self) -> None:
        self.pending.clear()
        self.confirmations.clear()
        self.audio_history.clear()
        self.cooldown_until = 0.0
        reset = getattr(self.model, "reset", None)
        if callable(reset):
            reset()

    def process(self, pcm_f32: bytes) -> bool:
        now = time.monotonic()
        if now < self.cooldown_until:
            return False
        pcm16 = float32_to_pcm16(pcm_f32)
        if pcm16.size == 0:
            return False
        self.pending.extend(pcm16.tobytes())
        detected = False

        while len(self.pending) >= FRAME_BYTES:
            frame = np.frombuffer(self.pending[:FRAME_BYTES], dtype="<i2").copy()
            del self.pending[:FRAME_BYTES]
            prediction = self.model.predict(frame)
            self.last_score = max(
                (float(score) for score in prediction.values()),
                default=0.0,
            )
            self.confirmations.append(self.last_score >= self.threshold)

            if self.debug and now - self.last_debug_at >= 1.0:
                print(
                    f"ADA openWakeWord: score={self.last_score:.3f} "
                    f"threshold={self.threshold:.3f}",
                    flush=True,
                )
                self.last_debug_at = now

            # Require at least two positive 80 ms predictions among three
            # consecutive frames to suppress isolated score spikes.
            if len(self.confirmations) == 3 and sum(self.confirmations) >= 2:
                detected = True
                self.confirmations.clear()
                self.pending.clear()
                self.cooldown_until = time.monotonic() + 1.5
                if self.debug:
                    print(
                        f"ADA openWakeWord detected: score={self.last_score:.3f}",
                        flush=True,
                    )
                break

        return detected
