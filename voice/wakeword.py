#!/usr/bin/env python3
"""Lightweight, offline template wake-word detector for ADA (16 kHz mono float32)."""
from __future__ import annotations

import argparse
import os
import subprocess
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


def record_template(seconds: int = 5):
    if not 3 <= seconds <= 15:
        raise ValueError("مدت ضبط باید بین ۳ تا ۱۵ ثانیه باشد.")
    TEMPLATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = TEMPLATE_DIR / f"ada-{int(time.time())}.wav"
    command = ["pw-record", "--rate", str(RATE), "--channels", "1",
               "--format", "s16", str(target)]
    print(f"در {seconds} ثانیه، چند بار با لحن طبیعی و فاصله‌های کوتاه بگو «آدا»...")
    proc = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        time.sleep(seconds)
        if proc.poll() is None:
            proc.terminate()
        _, error = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        target.unlink(missing_ok=True)
        raise RuntimeError("ضبط به‌موقع متوقف نشد.")
    if proc.returncode not in (0, 1) or not target.is_file() or target.stat().st_size <= 44:
        target.unlink(missing_ok=True)
        raise RuntimeError("ضبط نمونه ناموفق بود: " + (error or "").strip())
    with wave.open(str(target), "rb") as f:
        if f.getnchannels() != 1 or f.getsampwidth() != 2 or f.getframerate() != RATE:
            raise RuntimeError("قالب WAV ضبط‌شده معتبر نیست.")
        samples = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    features = _features(samples)
    if features.shape[0] < 8:
        target.unlink(missing_ok=True)
        raise RuntimeError("گفتار کافی ضبط نشد؛ نزدیک‌تر به میکروفن و واضح‌تر تکرار کن.")
    target.chmod(0o600)
    print(f"نمونه ذخیره شد: {target}")
    return target


class WakeWordDetector:
    """Sliding spectral-template matcher; no ASR or network calls while idle."""
    def __init__(self, threshold: float | None = None):
        self.threshold = float(threshold if threshold is not None else
                               os.environ.get("ADA_WAKE_THRESHOLD", "0.88"))
        self.templates: list[np.ndarray] = []
        TEMPLATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        for path in sorted(TEMPLATE_DIR.glob("*.wav")):
            try:
                with wave.open(str(path), "rb") as f:
                    if f.getnchannels() != 1 or f.getsampwidth() != 2 or f.getframerate() != RATE:
                        continue
                    audio = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
                features = _features(audio)
                if features.shape[0] >= 8:
                    self.templates.append(features)
            except (OSError, wave.Error):
                continue
        if not self.templates:
            raise RuntimeError("نمونهٔ بیدارباش ثبت نشده؛ دستور ثبت نمونه را اجرا کن.")
        self.history = deque(maxlen=max(90, max(t.shape[0] for t in self.templates) + 20))
        self.cooldown_until = 0.0

    @staticmethod
    def _score(candidate: np.ndarray, template: np.ndarray) -> float:
        # Resample candidate frames to the template's time axis and compare
        # normalized spectral trajectories. Several lengths are tested by caller.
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
        feats = _features(audio)
        if feats.size == 0:
            return False
        self.history.extend(feats)
        history = np.asarray(self.history, dtype=np.float32)
        best = -1.0
        for template in self.templates:
            length = template.shape[0]
            for scale in (0.78, 0.90, 1.0, 1.12, 1.25):
                count = max(8, int(round(length * scale)))
                if history.shape[0] < count:
                    continue
                candidate = history[-count:]
                best = max(best, self._score(candidate, template))
        if best >= self.threshold:
            self.cooldown_until = time.monotonic() + 1.5
            self.history.clear()
            return True
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="ثبت نمونهٔ آفلاین کلمهٔ بیدارباش آدا")
    parser.add_argument("action", choices=("enroll", "list"))
    parser.add_argument("--seconds", type=int, default=7)
    args = parser.parse_args()
    if args.action == "enroll":
        try:
            record_template(args.seconds)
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
