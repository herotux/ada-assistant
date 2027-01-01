#!/usr/bin/env python3
"""Local speaker embeddings, private profiles, and per-profile command permissions."""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import uuid
import wave
from pathlib import Path
from typing import Any

import numpy as np
from voice import settings as _settings

ROOT = Path(__file__).resolve().parents[1]
STATE_DIR = Path(os.environ.get("ADA_STATE_DIR", Path.home() / ".local/state/ada"))
IDENTITY_DIR = STATE_DIR / "identity"
PROFILES_FILE = IDENTITY_DIR / "profiles.json"
SAMPLES_DIR = IDENTITY_DIR / "samples"
MODEL_PATH = Path(os.environ.get(
    "ADA_SPEAKER_MODEL",
    ROOT / "third_party/speaker-recognition/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx",
))

KNOWN_PERMISSIONS = {
    "general", "music", "system_status", "notes", "reminders",
    "email_read", "email_search", "email_mark_read", "vehicle", "terminal", "admin",
}
_EXTRACTOR = None


def _secure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        path.chmod(0o700)
    except OSError:
        pass


def _write_profiles(data: dict[str, Any]) -> None:
    _secure_dir(IDENTITY_DIR)
    temp = PROFILES_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        temp.chmod(0o600)
    except OSError:
        pass
    temp.replace(PROFILES_FILE)
    try:
        PROFILES_FILE.chmod(0o600)
    except OSError:
        pass


def _read_profiles() -> dict[str, Any]:
    _secure_dir(IDENTITY_DIR)
    if not PROFILES_FILE.exists():
        return {"schema_version": 2, "profiles": []}
    try:
        data = json.loads(PROFILES_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"فایل پروفایل‌ها قابل خواندن نیست: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("profiles"), list):
        raise RuntimeError("ساختار فایل پروفایل‌ها معتبر نیست؛ فایل دست‌نخورده ماند.")
    data.setdefault("schema_version", 2)
    return data


def _find(data: dict[str, Any], profile_id: str) -> dict[str, Any]:
    for profile in data["profiles"]:
        if profile.get("id") == profile_id:
            return profile
    raise ValueError("پروفایل پیدا نشد: " + profile_id)


def list_profiles() -> list[dict[str, Any]]:
    return list(_read_profiles()["profiles"])


def add_profile(name: str, permissions: list[str] | None = None) -> dict[str, Any]:
    name = " ".join(name.strip().split())
    if not name or len(name) > 64:
        raise ValueError("نام پروفایل باید بین ۱ تا ۶۴ نویسه باشد.")
    granted = sorted(set(permissions or ["general"]))
    unknown = set(granted) - KNOWN_PERMISSIONS
    if unknown:
        raise ValueError("مجوز ناشناخته: " + ", ".join(sorted(unknown)))
    data = _read_profiles()
    if any(p.get("name", "").casefold() == name.casefold() for p in data["profiles"]):
        raise ValueError("پروفایلی با این نام از قبل وجود دارد.")
    profile = {
        "id": uuid.uuid4().hex[:12], "name": name, "enabled": True,
        "permissions": granted, "samples": [], "embeddings": [],
        "created_at": int(time.time()),
    }
    data["profiles"].append(profile)
    data["schema_version"] = 2
    _write_profiles(data)
    return profile


def set_permission(profile_id: str, permission: str, allowed: bool) -> dict[str, Any]:
    if permission not in KNOWN_PERMISSIONS:
        raise ValueError("مجوز ناشناخته: " + permission)
    data = _read_profiles()
    profile = _find(data, profile_id)
    current = set(profile.get("permissions", []))
    (current.add if allowed else current.discard)(permission)
    profile["permissions"] = sorted(current)
    _write_profiles(data)
    return profile


def remove_profile(profile_id: str) -> None:
    data = _read_profiles()
    _find(data, profile_id)
    data["profiles"] = [p for p in data["profiles"] if p.get("id") != profile_id]
    _write_profiles(data)
    sample_dir = SAMPLES_DIR / profile_id
    if sample_dir.exists():
        import shutil
        shutil.rmtree(sample_dir)


def has_permission(profile_id: str, permission: str) -> bool:
    if permission not in KNOWN_PERMISSIONS:
        return False
    try:
        profile = _find(_read_profiles(), profile_id)
    except (ValueError, RuntimeError):
        return False
    return bool(profile.get("enabled")) and permission in profile.get("permissions", [])


def _extractor():
    global _EXTRACTOR
    if _EXTRACTOR is not None:
        return _EXTRACTOR
    if not MODEL_PATH.is_file():
        raise RuntimeError(f"مدل تشخیص گوینده پیدا نشد: {MODEL_PATH}")
    try:
        import sherpa_onnx
    except ImportError as exc:
        raise RuntimeError("بسته sherpa-onnx نصب نیست؛ دوباره ./install-voice.sh را اجرا کن.") from exc
    config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
        model=str(MODEL_PATH),
        num_threads=max(1, int(os.environ.get("ADA_SPEAKER_THREADS", "1"))),
        debug=False,
        provider="cpu",
    )
    if not config.validate():
        raise RuntimeError(f"تنظیمات موتور تشخیص گوینده معتبر نیست: {config}")
    _EXTRACTOR = sherpa_onnx.SpeakerEmbeddingExtractor(config)
    return _EXTRACTOR


def compute_embedding(samples: np.ndarray, sample_rate: int) -> list[float]:
    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    if sample_rate <= 0 or audio.size < int(sample_rate * 1.5):
        raise ValueError("برای شناسایی صدا حداقل ۱٫۵ ثانیه گفتار لازم است.")
    if not np.all(np.isfinite(audio)):
        raise ValueError("نمونه صوتی نامعتبر است.")
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak < 0.008:
        raise ValueError("صدای ضبط‌شده خیلی ضعیف است.")
    stream = _extractor().create_stream()
    stream.accept_waveform(sample_rate=sample_rate, waveform=np.ascontiguousarray(audio))
    stream.input_finished()
    extractor = _extractor()
    if not extractor.is_ready(stream):
        raise ValueError("گفتار برای استخراج ویژگی کافی نیست.")
    vector = np.asarray(extractor.compute(stream), dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    if not np.isfinite(norm) or norm < 1e-8:
        raise ValueError("ویژگی صوتی قابل استخراج نیست.")
    return (vector / norm).astype(float).tolist()


def _read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise ValueError("فایل نمونه باید PCM شانزده‌بیتی و تک‌کاناله باشد.")
        rate = wav.getframerate()
        data = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
    return data.astype(np.float32) / 32768.0, rate


def enroll_sample(profile_id: str, seconds: int = 7) -> Path:
    if not 3 <= seconds <= 15:
        raise ValueError("مدت نمونه باید بین ۳ تا ۱۵ ثانیه باشد.")
    data = _read_profiles()
    profile = _find(data, profile_id)
    _secure_dir(SAMPLES_DIR)
    target_dir = SAMPLES_DIR / profile_id
    _secure_dir(target_dir)
    target = target_dir / f"sample-{int(time.time())}-{uuid.uuid4().hex[:6]}.wav"
    cmd = ["pw-record", "--rate", "48000", "--channels", "1", "--format", "s16", str(target)]
    print(f"برای ثبت نمونه صدای «{profile['name']}» به مدت {seconds} ثانیه صحبت کن...")
    try:
        process = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    except OSError as exc:
        raise RuntimeError(f"اجرای pw-record ناموفق بود: {exc}") from exc
    try:
        time.sleep(seconds)
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
        _, error = process.communicate(timeout=6)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        target.unlink(missing_ok=True)
        raise RuntimeError("ضبط صدا به‌موقع متوقف نشد.")
    if process.returncode not in (0, 1) or not target.is_file() or target.stat().st_size <= 44:
        target.unlink(missing_ok=True)
        raise RuntimeError("ضبط نمونه ناموفق بود. " + (error or "").strip())
    try:
        target.chmod(0o600)
        samples, rate = _read_wav(target)
        embedding = compute_embedding(samples, rate)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    profile.setdefault("samples", []).append(str(target.relative_to(IDENTITY_DIR)))
    profile["samples"] = profile["samples"][-10:]
    profile.setdefault("embeddings", []).append(embedding)
    profile["embeddings"] = profile["embeddings"][-10:]
    _write_profiles(data)
    return target


def identify_audio(samples: np.ndarray, sample_rate: int = 16000) -> dict[str, Any] | None:
    """Return a profile only on a confident, unambiguous embedding match; otherwise None."""
    data = _read_profiles()
    candidates = []
    for profile in data["profiles"]:
        if not profile.get("enabled"):
            continue
        vectors = profile.get("embeddings") or []
        if vectors:
            candidates.append((profile, vectors))
    if not candidates:
        return None
    try:
        query = np.asarray(compute_embedding(samples, sample_rate), dtype=np.float32)
    except (RuntimeError, ValueError):
        return None
    scores = []
    for profile, vectors in candidates:
        try:
            matrix = np.asarray(vectors, dtype=np.float32)
            if matrix.ndim != 2 or matrix.shape[1] != query.size:
                continue
            centroid = np.mean(matrix, axis=0)
            norm = float(np.linalg.norm(centroid))
            if norm < 1e-8:
                continue
            centroid /= norm
            scores.append((float(np.dot(query, centroid)), profile))
        except (ValueError, TypeError):
            continue
    if not scores:
        return None
    scores.sort(key=lambda item: item[0], reverse=True)
    settings = _settings.load_settings()
    threshold = float(settings.get("speaker_threshold", os.environ.get("ADA_SPEAKER_THRESHOLD", "0.60")))
    margin = float(settings.get("speaker_margin", os.environ.get("ADA_SPEAKER_MARGIN", "0.05")))
    if scores[0][0] < threshold:
        return None
    if len(scores) > 1 and scores[0][0] - scores[1][0] < margin:
        return None
    return scores[0][1]


def required_permission(command: str) -> str:
    text = " ".join(command.split())
    if text in ("خروج", "تمام", "پایان", "exit", "quit"):
        return "admin"
    if any(x in text for x in ("همه ایمیل", "ایمیل ها رو خوانده", "ایمیل‌ها رو خوانده", "علامت بزن")):
        return "email_mark_read"
    if "ایمیل" in text and any(x in text for x in ("درباره", "حاوی", "با عبارت", "جستجو", "جست‌وجو", "شامل")):
        return "email_search"
    if "ایمیل" in text:
        return "email_read"
    if any(x in text for x in ("آهنگ", "موسیقی", "پلی لیست", "پلی‌لیست", "پخش کن", "مکث", "ادامه بده", "آهنگ بعدی", "آهنگ قبلی", "صدا رو زیاد", "صدا رو کم")):
        return "music"
    if any(x in text for x in ("شیشه", "چراغ کابین", "چراغ داخل", "رله", "برق تجهیزات", "خودرو")):
        return "vehicle"
    if any(x in text for x in ("ترمینال", "خط فرمان")):
        return "terminal"
    if any(x in text for x in ("یادداشت", "آخرین یادداشت")):
        return "notes"
    if any(x in text for x in ("یادآوری", "قرار ثبت", "برنامه امروز", "قرارهای امروز")):
        return "reminders"
    if any(x in text for x in ("وضعیت سیستم", "وضعیت رزبری", "مشخصات سیستم", "دمای پردازنده", "اسم دستگاه", "نام دستگاه", "مدل رزبری", "سیستم عامل")):
        return "system_status"
    return "general"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="مدیریت محلی پروفایل‌های صوتی آدا")
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser("add", help="ساخت پروفایل")
    create.add_argument("name")
    create.add_argument("--permissions", default="general")
    commands.add_parser("list", help="نمایش پروفایل‌ها")
    enroll = commands.add_parser("enroll", help="ضبط و ثبت ویژگی صدای پروفایل")
    enroll.add_argument("profile_id")
    enroll.add_argument("--seconds", type=int, default=7)
    for action in ("grant", "revoke"):
        item = commands.add_parser(action)
        item.add_argument("profile_id")
        item.add_argument("permission", choices=sorted(KNOWN_PERMISSIONS))
    delete = commands.add_parser("remove")
    delete.add_argument("profile_id")
    return parser


def main() -> int:
    args = _parser().parse_args()
    try:
        if args.action == "add":
            profile = add_profile(args.name, [x.strip() for x in args.permissions.split(",") if x.strip()])
            print(f"پروفایل ساخته شد: {profile['name']} | شناسه: {profile['id']} | مجوزها: {', '.join(profile['permissions'])}")
        elif args.action == "list":
            profiles = list_profiles()
            if not profiles:
                print("هنوز پروفایلی ثبت نشده است.")
            for p in profiles:
                print(f"{p['id']} | {p['name']} | {'فعال' if p.get('enabled') else 'غیرفعال'} | مجوزها: {', '.join(p.get('permissions', [])) or 'بدون مجوز'} | نمونه معتبر: {len(p.get('embeddings', []))}")
        elif args.action == "enroll":
            print("نمونه و ویژگی صوتی ثبت شد:", enroll_sample(args.profile_id, args.seconds))
        elif args.action in ("grant", "revoke"):
            p = set_permission(args.profile_id, args.permission, args.action == "grant")
            print(f"مجوزهای «{p['name']}»: {', '.join(p['permissions']) or 'بدون مجوز'}")
        elif args.action == "remove":
            remove_profile(args.profile_id)
            print("پروفایل، ویژگی‌ها و نمونه‌های صوتی آن حذف شدند.")
        return 0
    except (ValueError, RuntimeError, OSError) as exc:
        print("خطا:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
