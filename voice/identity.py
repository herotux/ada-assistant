#!/usr/bin/env python3
"""Private local speaker profiles and per-profile permissions for ADA.

This module stores enrollment recordings and access policy. It deliberately does
not claim to recognize a speaker: a verified embedding backend must be installed
and calibrated before profiles can authorize commands.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

STATE_DIR = Path(os.environ.get("ADA_STATE_DIR", Path.home() / ".local/state/ada"))
IDENTITY_DIR = STATE_DIR / "identity"
PROFILES_FILE = IDENTITY_DIR / "profiles.json"
SAMPLES_DIR = IDENTITY_DIR / "samples"

# Permission names are stable policy identifiers, not UI labels.
KNOWN_PERMISSIONS = {
    "general", "music", "system_status", "notes", "reminders",
    "email_read", "email_search", "email_mark_read", "admin",
}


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
        return {"schema_version": 1, "profiles": []}
    try:
        data = json.loads(PROFILES_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"فایل پروفایل‌ها قابل خواندن نیست: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("profiles"), list):
        raise RuntimeError("ساختار فایل پروفایل‌ها معتبر نیست؛ فایل برای جلوگیری از حذف اطلاعات دست‌نخورده ماند.")
    return data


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
        "id": uuid.uuid4().hex[:12],
        "name": name,
        "enabled": True,
        "permissions": granted,
        "samples": [],
        "created_at": int(time.time()),
    }
    data["profiles"].append(profile)
    _write_profiles(data)
    return profile


def set_permission(profile_id: str, permission: str, allowed: bool) -> dict[str, Any]:
    if permission not in KNOWN_PERMISSIONS:
        raise ValueError("مجوز ناشناخته: " + permission)
    data = _read_profiles()
    profile = _find(data, profile_id)
    current = set(profile.get("permissions", []))
    if allowed:
        current.add(permission)
    else:
        current.discard(permission)
    profile["permissions"] = sorted(current)
    _write_profiles(data)
    return profile


def remove_profile(profile_id: str) -> None:
    data = _read_profiles()
    profile = _find(data, profile_id)
    data["profiles"] = [p for p in data["profiles"] if p.get("id") != profile_id]
    _write_profiles(data)
    sample_dir = SAMPLES_DIR / profile_id
    if sample_dir.exists():
        import shutil
        shutil.rmtree(sample_dir)


def _find(data: dict[str, Any], profile_id: str) -> dict[str, Any]:
    for profile in data["profiles"]:
        if profile.get("id") == profile_id:
            return profile
    raise ValueError("پروفایل پیدا نشد: " + profile_id)


def has_permission(profile_id: str, permission: str) -> bool:
    if permission not in KNOWN_PERMISSIONS:
        return False
    try:
        profile = _find(_read_profiles(), profile_id)
    except (ValueError, RuntimeError):
        return False
    return bool(profile.get("enabled")) and permission in profile.get("permissions", [])


def enroll_sample(profile_id: str, seconds: int = 6) -> Path:
    """Record a clean enrollment sample; no identity decision is made here."""
    if not 3 <= seconds <= 15:
        raise ValueError("مدت نمونه باید بین ۳ تا ۱۵ ثانیه باشد.")
    data = _read_profiles()
    profile = _find(data, profile_id)
    _secure_dir(SAMPLES_DIR)
    target_dir = SAMPLES_DIR / profile_id
    _secure_dir(target_dir)
    target = target_dir / f"sample-{int(time.time())}-{uuid.uuid4().hex[:6]}.wav"
    recorder = "pw-record"
    cmd = [recorder, "--rate", "48000", "--channels", "1", "--format", "s16", str(target)]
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
        _, error = process.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        target.unlink(missing_ok=True)
        raise RuntimeError("ضبط صدا به‌موقع متوقف نشد.")
    if process.returncode not in (0, 1) or not target.is_file() or target.stat().st_size <= 44:
        target.unlink(missing_ok=True)
        raise RuntimeError("ثبت نمونه صدا ناموفق بود. " + (error or "").strip())
    try:
        target.chmod(0o600)
    except OSError:
        pass
    profile.setdefault("samples", []).append(str(target.relative_to(IDENTITY_DIR)))
    profile["samples"] = profile["samples"][-10:]
    _write_profiles(data)
    return target


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="مدیریت محلی پروفایل‌های صوتی آدا")
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser("add", help="ساخت پروفایل")
    create.add_argument("name")
    create.add_argument("--permissions", default="general", help="مجوزها با کاما جدا شوند")
    commands.add_parser("list", help="نمایش پروفایل‌ها")
    enroll = commands.add_parser("enroll", help="ثبت نمونه صدای پروفایل")
    enroll.add_argument("profile_id")
    enroll.add_argument("--seconds", type=int, default=6)
    grant = commands.add_parser("grant", help="دادن مجوز")
    grant.add_argument("profile_id")
    grant.add_argument("permission", choices=sorted(KNOWN_PERMISSIONS))
    revoke = commands.add_parser("revoke", help="گرفتن مجوز")
    revoke.add_argument("profile_id")
    revoke.add_argument("permission", choices=sorted(KNOWN_PERMISSIONS))
    delete = commands.add_parser("remove", help="حذف پروفایل و نمونه‌هایش")
    delete.add_argument("profile_id")
    return parser


def main() -> int:
    args = _parser().parse_args()
    try:
        if args.action == "add":
            permissions = [x.strip() for x in args.permissions.split(",") if x.strip()]
            profile = add_profile(args.name, permissions)
            print(f"پروفایل ساخته شد: {profile['name']} | شناسه: {profile['id']} | مجوزها: {', '.join(profile['permissions'])}")
        elif args.action == "list":
            profiles = list_profiles()
            if not profiles:
                print("هنوز پروفایلی ثبت نشده است.")
            for p in profiles:
                print(f"{p['id']} | {p['name']} | {'فعال' if p.get('enabled') else 'غیرفعال'} | مجوزها: {', '.join(p.get('permissions', [])) or 'بدون مجوز'} | نمونه‌ها: {len(p.get('samples', []))}")
        elif args.action == "enroll":
            print("نمونه ثبت شد:", enroll_sample(args.profile_id, args.seconds))
        elif args.action in ("grant", "revoke"):
            profile = set_permission(args.profile_id, args.permission, args.action == "grant")
            print(f"مجوزهای «{profile['name']}»: {', '.join(profile['permissions']) or 'بدون مجوز'}")
        elif args.action == "remove":
            remove_profile(args.profile_id)
            print("پروفایل و نمونه‌های صوتی آن حذف شدند.")
        return 0
    except (ValueError, RuntimeError) as exc:
        print("خطا:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
