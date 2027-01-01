#!/usr/bin/env python3
"""Lightweight, offline template wake-word detector for ADA (16 kHz mono float32)."""
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
import wave
from collections import deque
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get("ADA_STATE_DIR", Path.home() / ".local/state/ada")) / "wakeword"
TEMPLATE_DIR = STATE / "templates"
RATE = 16000
FRAME = 400
HOP = 160
FFT = 512
BINS = 32


def _features(audio: np.ndarray) -> np.ndarray:
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if audio.size < FRAME:
        return np.empty((0, BINS), dtype=np.float32)
    window = np.hamming(FRAME).astype(np.float32)
    edges = np.linspace(2, FFT // 2, BINS + 1, dtype=int)
    rows = []
    for start in range(0, audio.size - FRAME + 1, HOP):
        frame = audio[start:start + FRAME]
        if float(np.sqrt(np.mean(frame * frame))) < 0.003:
            continue
        spectrum = np.abs(np.fft.rfft(frame * window, n=FFT)).astype(np.float32)
        bands = np.array([np.mean(spectrum[edges[i]:edges[i + 1]] ** 2)
                          for i in range(BINS)], dtype=np.float32)
        row = np.log(bands + 1e-7)
        row -= np.mean(row)
        norm = float(np.linalg.norm(row))
        if norm > 1e-6:
            rows.append(row / norm)
    return np.asarray(rows, dtype=np.float32)


def _utterance_features(audio: np.ndarray) -> list[np.ndarray]:
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    active = []
    segments = []
    silence = 0
    for start in range(0, max(0, audio.size - FRAME + 1), HOP):
        frame = audio[start:start + FRAME]
        voiced = float(np.sqrt(np.mean(frame * frame))) >= 0.003
        if voiced:
            active.append(frame)
            silence = 0
        elif active:
            silence += 1
            if silence >= 8:
                segment = np.concatenate(active)
                feat = _features(segment)
                if feat.shape[0] >= 8:
                    segments.append(feat)
                active, silence = [], 0
    if active:
        feat = _features(np.concatenate(active))
        if feat.shape[0] >= 8:
            segments.append(feat)
    return segments


def record_template(seconds: int = 5, phrase: str = "آدا"):
    if not 3 <= seconds <= 15:
        raise ValueError("مدت ضبط باید بین ۳ تا ۱۵ ثانیه باشد.")
    phrase = " ".join(str(phrase).strip().split())
    if not phrase or len(phrase) > 32:
        raise ValueError("عبارت بیدارباش باید بین ۱ تا ۳۲ نویسه باشد.")
    TEMPLATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = TEMPLATE_DIR / f"wake-{int(time.time())}.wav"
    command = ["pw-record", "--rate", str(RATE), "--channels", "1",
               "--format", "s16", str(target)]
    print(f"در {seconds} ثانیه، چند بار با لحن طبیعی و فاصله‌های کوتاه بگو «{phrase}»...")
    proc = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        time.sleep(seconds)
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
        _, error = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        target.unlink(missing_ok=True)
        raise RuntimeError("ضبط به‌موقع متوقف نشد.")
    if proc.returncode not in (0, 1, -signal.SIGINT) or not target.is_file() or target.stat().st_size <= 44:
        target.unlink(missing_ok=True)
        raise RuntimeError("ضبط نمونه ناموفق بود: " + (error or "").strip())
    with wave.open(str(target), "rb") as f:
        if f.getnchannels() != 1 or f.getsampwidth() != 2 or f.getframerate() != RATE:
            raise RuntimeError("قالب WAV ضبط‌شده معتبر نیست.")
        samples = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    features = _utterance_features(samples)
    if not features:
        target.unlink(missing_ok=True)
        raise RuntimeError("گفتار کافی ضبط نشد؛ نزدیک‌تر به میکروفن و واضح‌تر تکرار کن.")
    target.chmod(0o600)
    print(f"نمونه ذخیره شد: {target}")
    return target


class WakeWordDetector:
    """Streaming detector that compares isolated recent speech segments."""
    def __init__(self, threshold: float | None = None):
        self.threshold = float(threshold if threshold is not None else
                               os.environ.get("ADA_WAKE_THRESHOLD", "0.80"))
        self.debug = os.environ.get("ADA_WAKE_DEBUG", "0") == "1"
        self.templates: list[np.ndarray] = []
        TEMPLATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        for path in sorted(TEMPLATE_DIR.glob("*.wav")):
            try:
                with wave.open(str(path), "rb") as f:
                    if f.getnchannels() != 1 or f.getsampwidth() != 2 or f.getframerate() != RATE:
                        continue
                    audio = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
                self.templates.extend(_utterance_features(audio))
            except (OSError, wave.Error):
                continue
        if not self.templates:
            raise RuntimeError("نمونهٔ بیدارباش ثبت نشده؛ دستور ثبت نمونه را اجرا کن.")
        self.audio_history = deque(maxlen=45)  # 1.8 seconds at 40 ms per input frame
        self.cooldown_until = 0.0
        self.last_debug_at = 0.0

    @staticmethod
    def _score(candidate: np.ndarray, template: np.ndarray) -> float:
        positions = np.linspace(0, candidate.shape[0] - 1, template.shape[0])
        lo = np.floor(positions).astype(int)
        hi = np.minimum(lo + 1, candidate.shape[0] - 1)
        frac = (positions - lo)[:, None]
        aligned = candidate[lo] * (1.0 - frac) + candidate[hi] * frac
        denom = np.linalg.norm(aligned, axis=1) * np.linalg.norm(template, axis=1)
        similarity = np.sum(aligned * template, axis=1) / np.maximum(denom, 1e-6)
        return float(np.mean(similarity))

    def process(self, pcm_f32: bytes) -> bool:
        if time.monotonic() < self.cooldown_until:
            return False
        audio = np.frombuffer(pcm_f32, dtype="<f4")
        if audio.size == 0:
            return False
        self.audio_history.append(audio.copy())

        # Re-segment the short raw-audio window on every call. This prevents
        # unrelated earlier speech from contaminating the end of the match.
        recent_audio = np.concatenate(tuple(self.audio_history))
        segments = _utterance_features(recent_audio)
        if not segments:
            now = time.monotonic()
            if self.debug and now - self.last_debug_at >= 1.0:
                rms = float(np.sqrt(np.mean(recent_audio * recent_audio))) if recent_audio.size else 0.0
                print(f"ADA wake debug: listening rms={rms:.4f} (no speech segment)",
                      file=sys.stderr, flush=True)
                self.last_debug_at = now
            return False
        candidate = segments[-1]
        if candidate.shape[0] < 8:
            return False

        best = -1.0
        for template in self.templates:
            for scale in (0.72, 0.84, 0.94, 1.0, 1.08, 1.18, 1.32):
                count = max(8, int(round(template.shape[0] * scale)))
                if abs(candidate.shape[0] - count) > max(3, int(count * 0.22)):
                    continue
                best = max(best, self._score(candidate, template))

        now = time.monotonic()
        if self.debug and now - self.last_debug_at >= 1.0:
            print(f"ADA wake debug: frames={candidate.shape[0]} score={best:.3f} threshold={self.threshold:.3f}",
                  file=sys.stderr, flush=True)
            self.last_debug_at = now
        if best >= self.threshold:
            if self.debug:
                print(f"ADA wake detected: score={best:.3f}", file=sys.stderr, flush=True)
            self.cooldown_until = now + 1.5
            self.audio_history.clear()
            return True
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="ثبت نمونهٔ آفلاین کلمهٔ بیدارباش آدا")
    parser.add_argument("action", choices=("enroll", "list"))
    parser.add_argument("--seconds", type=int, default=7)
    parser.add_argument("--phrase", default="آدا")
    args = parser.parse_args()
    if args.action == "enroll":
        try:
            record_template(args.seconds, args.phrase)
            print("ثبت انجام شد. برای دقت بهتر، چند نمونه در نوبت‌های جداگانه ضبط کن.")
            return 0
        except (OSError, RuntimeError, ValueError) as exc:
            print("خطا:", exc)
            return 2
    files = sorted(TEMPLATE_DIR.glob("*.wav")) if TEMPLATE_DIR.exists() else []
    print(f"{len(files)} نمونهٔ بیدارباش ثبت شده است.")
    for path in files:
        print(path.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
