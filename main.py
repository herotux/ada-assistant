#!/usr/bin/env python3
"""ADA: minimal Persian command assistant for Linux."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import Sequence

TERMINAL_CANDIDATES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("x-terminal-emulator", ()),
    ("lxterminal", ()),
    ("xfce4-terminal", ()),
    ("gnome-terminal", ()),
    ("konsole", ()),
    ("xterm", ()),
)

OPEN_TERMINAL_PHRASES = {
    "ترمینال رو باز کن",
    "ترمینال را باز کن",
    "ترمینال باز کن",
    "terminal ro baz kon",
    "terminal ra baz kon",
    "open terminal",
}
EXIT_PHRASES = {"خروج", "تمام", "exit", "quit"}


def normalize(text: str) -> str:
    """Normalize common Persian/Arabic character variants and whitespace."""
    return (
        text.strip()
        .replace("ي", "ی")
        .replace("ك", "ک")
        .replace("‌", " ")
        .replace("  ", " ")
        .lower()
    )


def find_terminal() -> tuple[str, Sequence[str]] | None:
    """Return a configured terminal executable and its fixed arguments."""
    preferred = os.environ.get("ADA_TERMINAL", "").strip()
    if preferred:
        executable = shutil.which(preferred)
        return (executable, ()) if executable else None

    for name, args in TERMINAL_CANDIDATES:
        executable = shutil.which(name)
        if executable:
            return executable, args
    return None


def open_terminal() -> bool:
    terminal = find_terminal()
    if terminal is None:
        print("آدا: ترمینال گرافیکی پیدا نشد. محیط دسکتاپ یا ADA_TERMINAL را بررسی کن.")
        return False

    executable, args = terminal
    try:
        subprocess.Popen([executable, *args], close_fds=True)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"آدا: باز کردن ترمینال ناموفق بود: {exc}")
        return False

    print("آدا: ترمینال باز شد.")
    return True


def handle_command(command: str) -> bool:
    """Handle one command. Return False when the user asks to exit."""
    phrase = normalize(command)
    if phrase in EXIT_PHRASES:
        print("آدا: فعلاً خداحافظ!")
        return False
    if phrase in OPEN_TERMINAL_PHRASES:
        open_terminal()
        return True
    if phrase:
        print("آدا: فعلاً فقط فرمان «ترمینال رو باز کن» رو می‌فهمم.")
    return True


def main() -> int:
    if not sys.stdin.isatty():
        print("آدا برای دریافت فرمان متنی باید در ترمینال اجرا شود.")
        return 2

    print("سلام، من آدا هستم.")
    print("فرمان: «ترمینال رو باز کن» | خروج: «خروج»")
    while True:
        try:
            command = input("تو: ")
        except (EOFError, KeyboardInterrupt):
            print("\nآدا: فعلاً خداحافظ!")
            return 0
        if not handle_command(command):
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
