#!/usr/bin/env python3
"""Offline Persian Tiny-Ava v2 speech synthesis for ADA."""
from __future__ import annotations

import os
import re
import struct
import subprocess
import tempfile
import threading
import wave
from collections import OrderedDict
from pathlib import Path

from voice import settings as _settings

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "third_party" / "tiny-ava"
SAMPLE_RATE = 24000
VOICE_IDS = {"parisa": 0, "mana": 2}
SYMBOLS = [
    "<pad>", "<bos>", "<eos>", "<sp>", "<unk>", ",", ".", "?", "!", ";", ":", '"', "'", "(", ")", "—", "…",
    "p", "b", "t", "d", "k", "ɡ", "f", "v", "θ", "ð", "s", "z", "ʃ", "ʒ", "h",
    "m", "n", "ŋ", "l", "ɹ", "j", "w", "tʃ", "dʒ", "ɾ", "ʔ", "q", "x", "r",
    "ə", "ɐ", "ɚ", "ᵻ", "ɪ", "i", "iː", "ɛ", "æ", "ʌ", "ɑː", "ɔ", "ɔː", "ʊ", "uː", "ɜː",
    "eɪ", "aɪ", "ɔɪ", "oʊ", "aʊ", "iə", "oː", "ɑːɹ", "ɔːɹ", "oːɹ", "ɪɹ", "ɛɹ", "ʊɹ", "aɪɚ", "aɪə", "əl", "n̩",
    "a", "e", "o", "u", "ɑ",
]
SYMBOL_TO_ID = {s: i for i, s in enumerate(SYMBOLS)}
PHONE_SET = set(SYMBOLS[17:])
VOWELS = set(SYMBOLS[46:])
PUNCT = set(",.? !;:()—…'".replace(" ", ""))
REPR1_TO_IPA = {
    "a": "a", "A": "ɑ", "e": "e", "o": "o", "i": "i", "u": "u",
    "p": "p", "b": "b", "t": "t", "d": "d", "k": "k", "g": "ɡ", "q": "q", "?": "ʔ",
    "f": "f", "v": "v", "s": "s", "z": "z", "S": "ʃ", "Z": "ʒ", ";": "ʒ", "x": "x", "h": "h",
    "C": "tʃ", "j": "dʒ", "m": "m", "n": "n", "l": "l", "r": "r", "y": "j",
}
CHAR_MAP = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه", "ۀ": "ه", "ـ": "", "‌": "‌"})

class TinyAvaTTS:
    def __init__(self):
        self._lock = threading.RLock()
        self._sessions = None
        self._cache = OrderedDict()
        self._cache_size = 48
        self.voice = os.environ.get("ADA_TTS_VOICE", "mana").strip().lower()
        if self.voice not in VOICE_IDS:
            self.voice = "mana"

    def _load(self):
        if self._sessions is not None:
            return
        try:
            import onnxruntime as ort
            import numpy as np
        except ImportError as exc:
            raise RuntimeError("وابستگی‌های TTS نصب نیستند؛ ./install-voice.sh را دوباره اجرا کن.") from exc
        required = [
            MODEL_DIR / "g2p_encoder.onnx",
            MODEL_DIR / "g2p_decoder.onnx",
            MODEL_DIR / "tiny-ava-v2.onnx",
        ]
        missing = [str(p) for p in required if not p.is_file() or p.stat().st_size == 0]
        if missing:
            raise RuntimeError("مدل Tiny-Ava دانلود نشده؛ ./install-voice.sh را اجرا کن: " + ", ".join(missing))
        threads = max(1, min(4, os.cpu_count() or 1))
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self._sessions = (
            ort.InferenceSession(str(required[0]), options, providers=["CPUExecutionProvider"]),
            ort.InferenceSession(str(required[1]), options, providers=["CPUExecutionProvider"]),
            ort.InferenceSession(str(required[2]), options, providers=["CPUExecutionProvider"]),
            np,
        )

    @staticmethod
    def _normalize(text: str) -> str:
        text = text.translate(CHAR_MAP).replace("\u200c", " ")
        text = re.sub(r"[\u064b-\u065f\u0670]", "", text)
        text = text.replace("،", ",").replace("؟", "?").replace("؛", ";")
        text = re.sub(r"\s+", " ", text).strip()
        return text

    @staticmethod
    def _number_words(number: int) -> str:
        ones = ["صفر", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه",
                "ده", "یازده", "دوازده", "سیزده", "چهارده", "پانزده", "شانزده", "هفده", "هجده", "نوزده"]
        tens = ["", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"]
        hundreds = ["", "یکصد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد"]
        if number < 0:
            return "منفی " + TinyAvaTTS._number_words(-number)
        if number < 20:
            return ones[number]
        if number < 100:
            a, b = divmod(number, 10)
            return tens[a] + ((" و " + ones[b]) if b else "")
        if number < 1000:
            a, b = divmod(number, 100)
            return hundreds[a] + ((" و " + TinyAvaTTS._number_words(b)) if b else "")
        for base, label in ((1_000_000_000, "میلیارد"), (1_000_000, "میلیون"), (1000, "هزار")):
            if number >= base:
                a, b = divmod(number, base)
                return TinyAvaTTS._number_words(a) + " " + label + ((" و " + TinyAvaTTS._number_words(b)) if b else "")
        return str(number)

    @classmethod
    def _numbers_to_words(cls, text: str) -> str:
        digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        text = text.translate(digits)
        def replace(match):
            raw = match.group(0).replace(",", "")
            try:
                value = int(raw)
                if value > 999_999_999_999:
                    return raw
                return cls._number_words(value)
            except ValueError:
                return raw
        return re.sub(r"(?<![\w])\d[\d,]*(?![\w])", replace, text)

    def _g2p(self, clause: str) -> str:
        enc, dec, _, np = self._sessions
        ids = np.frombuffer(clause.encode("utf-8"), dtype=np.uint8).astype(np.int64) + 3
        ids = np.concatenate((ids, np.array([1], dtype=np.int64)))
        mask = np.ones_like(ids, dtype=np.int64)
        enc_out = enc.run(["encoder_hidden_states"], {
            "input_ids": ids.reshape(1, -1), "attention_mask": mask.reshape(1, -1)
        })[0]
        decoded = [0]
        for _ in range(256):
            decoder_ids = np.asarray(decoded, dtype=np.int64).reshape(1, -1)
            logits = dec.run(["logits"], {
                "decoder_input_ids": decoder_ids,
                "encoder_hidden_states": enc_out,
                "encoder_attention_mask": mask.reshape(1, -1),
            })[0]
            nxt = int(np.argmax(logits[0, -1, :]))
            if nxt == 1:
                break
            decoded.append(nxt)
        raw = bytes(i - 3 for i in decoded[1:] if 3 <= i <= 258)
        return raw.decode("utf-8", errors="replace").strip()

    @staticmethod
    def _repr_words(repr1: str):
        words = []
        for raw in repr1.strip().split():
            m = re.match(r"^(.*?)-(ye|e)$", raw)
            stem = (m.group(1).replace("-", "") if m and m.group(1) else raw.replace("-", ""))
            ezafe = m.group(2) if m and m.group(1) else ""
            if len(stem) >= 2 and stem[0] == "?" and stem[1] in "aAeoiu":
                stem = stem[1:]
            phones = []
            i = 0
            while i < len(stem):
                if stem[i:i+2] == "zh":
                    phones.append(["ʒ", 0]); i += 2; continue
                ipa = REPR1_TO_IPA.get(stem[i])
                if ipa:
                    phones.append([ipa, 0])
                i += 1
            for i in range(len(phones) - 1, -1, -1):
                if phones[i][0] in VOWELS:
                    phones[i][1] = 1
                    break
            for ch in ezafe:
                ipa = REPR1_TO_IPA.get(ch)
                if ipa:
                    phones.append([ipa, 2 if ipa in VOWELS else 0])
            if phones:
                words.append(phones)
        return words

    def _phonemize(self, text: str):
        _, _, _, np = self._sessions
        text = self._normalize(self._numbers_to_words(text))
        if not text:
            return None
        if text[-1] not in ".!?…":
            text += "."
        symbols, stress = ["<bos>"], [0]
        chunks = re.findall(r"[^,;:.?!()—…]+|[,;:.?!()—…]", text)
        for chunk in chunks:
            if len(chunk) == 1 and chunk in PUNCT:
                if symbols[-1] != chunk and chunk in SYMBOL_TO_ID:
                    symbols.append(chunk); stress.append(0)
                continue
            clause = chunk.strip()
            if not clause:
                continue
            repr1 = self._g2p(clause)
            for word in self._repr_words(repr1):
                if PHONE_SET.intersection([symbols[-1]]) or symbols[-1] == "<unk>":
                    symbols.append("<sp>"); stress.append(0)
                for phone, level in word:
                    symbols.append(phone if phone in PHONE_SET else "<unk>")
                    stress.append(level if phone in PHONE_SET else 0)
        symbols.append("<eos>"); stress.append(0)
        if not any(s in PHONE_SET for s in symbols):
            return None
        token_ids = np.asarray([[SYMBOL_TO_ID[s] for s in symbols]], dtype=np.int64)
        stress_ids = np.asarray([stress], dtype=np.int64)
        return token_ids, stress_ids

    def synthesize(self, text: str):
        self._load()
        _, _, tts, np = self._sessions
        normalized = self._normalize(text)
        if not normalized:
            return None
        settings = _settings.load_settings()
        self.voice = settings.get("tts_voice", self.voice)
        speed = float(settings.get("tts_speed", 1.0))
        pitch_shift = float(settings.get("tts_pitch_shift", 0.0))
        pitch_range = float(settings.get("tts_pitch_range", 1.05))
        cache_key = (normalized, self.voice, speed, pitch_shift, pitch_range)
        cached = self._cache.get(cache_key)
        if cached is not None:
            self._cache.move_to_end(cache_key)
            return cached.copy()
        # Split long replies into sentence-sized chunks to limit decoder memory.
        sentences = [s.strip() for s in re.split(r"(?<=[.!؟?…])\s+", normalized) if s.strip()]
        waves = []
        with self._lock:
            for sentence in sentences or [normalized]:
                phon = self._phonemize(sentence)
                if phon is None:
                    continue
                tokens, stress = phon
                if tokens.shape[1] > 512:
                    continue
                out = tts.run(["audio"], {
                    "tokens": tokens,
                    "stress": stress,
                    "voice": np.asarray([VOICE_IDS[self.voice]], dtype=np.int64),
                    "speed": np.asarray([speed], dtype=np.float32),
                    "pitch_shift": np.asarray([pitch_shift], dtype=np.float32),
                    "pitch_range": np.asarray([pitch_range], dtype=np.float32),
                })[0].reshape(-1).astype(np.float32)
                peak = float(np.max(np.abs(out))) if out.size else 0.0
                if peak > 0.99:
                    out *= 0.99 / peak
                if out.size:
                    waves.append(out)
        if not waves:
            return None
        audio = np.concatenate([part for i, part in enumerate(waves) if part.size])
        self._cache[normalized] = audio.copy()
        self._cache.move_to_end(normalized)
        while len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return audio

    def _play_audio(self, audio, player: str) -> bool:
        if audio is None or not len(audio):
            return False
        _, _, _, np = self._sessions
        volume = float(_settings.load_settings().get("tts_volume", 1.0))
        pcm = np.clip(audio * volume, -1.0, 1.0)
        pcm = (pcm * 32767.0).astype("<i2").tobytes()
        with tempfile.NamedTemporaryFile(prefix="ada-tts-", suffix=".wav", delete=False) as tmp:
            path = Path(tmp.name)
        try:
            with wave.open(str(path), "wb") as wav:
                wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(SAMPLE_RATE)
                wav.writeframes(pcm)
            if Path(player).name == "mpv":
                cmd = [player, "--no-video", "--really-quiet", "--audio-display=no",
                       "--terminal=no", "--force-window=no", "--", str(path)]
            else:
                # Compatibility fallback for minimal installations without MPV.
                cmd = [player, str(path)]
            subprocess.run(cmd, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=max(8, len(audio) / SAMPLE_RATE + 8), check=False)
        finally:
            path.unlink(missing_ok=True)
        return True

    def speak(self, text: str) -> bool:
        if not _settings.load_settings().get("tts_enabled", True):
            return False
        if os.environ.get("ADA_TTS", "1").lower() in {"0", "false", "off", "no"}:
            return False
        # Use MPV for TTS as well as music. MPV follows the system's
        # default PipeWire/PulseAudio sink and handles device-format conversion
        # (including 24 kHz mono WAV -> the active output profile) consistently.
        player_name = _settings.load_settings().get("tts_player", os.environ.get("ADA_TTS_PLAYER", "mpv"))\n        player = shutil_which(player_name)
        if not player:
            player = shutil_which("pw-play")
        if not player:
            return False
        try:
            # Synthesize and play one sentence at a time. The listener can
            # start hearing the first sentence without waiting for the whole
            # response to be synthesized.
            sentences = [s.strip() for s in re.split(r"(?<=[.!؟?…])\s+|\n+", text) if s.strip()]
            if not sentences:
                sentences = [text.strip()]
            played = False
            for sentence in sentences:
                audio = self.synthesize(sentence)
                if audio is not None and len(audio):
                    played = self._play_audio(audio, player) or played
            return played
        except Exception as exc:
            print(f"آدا: خطای موتور گفتار: {exc}", file=__import__("sys").stderr)
            return False

def shutil_which(name: str):
    import shutil
    return shutil.which(name)

_ENGINE = None
_ENGINE_LOCK = threading.Lock()

def _get_engine() -> TinyAvaTTS:
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            _ENGINE = TinyAvaTTS()
        return _ENGINE

def warmup() -> None:
    """Load ONNX models in the background before the first spoken response."""
    _get_engine()._load()

def speak(text: str) -> bool:
    return _get_engine().speak(text)
