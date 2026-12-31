#!/usr/bin/env python3
"""Optional local media, simulated vehicle, notes, reminders and email features for ADA."""
from __future__ import annotations

import email
import email.header
import imaplib
import json
import os
import re
import socket
import subprocess
import threading
import time
from email.utils import parseaddr
from pathlib import Path
from typing import Callable

HOME = Path.home()
STATE_DIR = Path(os.environ.get("ADA_STATE_DIR", HOME / ".local/state/ada"))
STATE_DIR.mkdir(parents=True, exist_ok=True)
CAR_FILE = STATE_DIR / "car-simulator.json"
NOTES_FILE = STATE_DIR / "notes.json"
REMINDERS_FILE = STATE_DIR / "reminders.json"
AGENDA_FILE = STATE_DIR / "agenda.json"

# Optional private environment file; never commit account credentials.
PRIVATE_ENV = HOME / ".config/ada/credentials.env"
if PRIVATE_ENV.is_file():
    try:
        for raw in PRIVATE_ENV.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip(chr(34) + chr(39)))
    except OSError:
        pass
MPV_SOCKET = Path(os.environ.get("ADA_MPV_SOCKET", "/tmp/ada-mpv.sock"))
MUSIC_DIR = Path(os.environ.get("ADA_MUSIC_DIR", HOME / "Music")).expanduser()
AUDIO_EXTENSIONS = {".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".wma"}

_LOCK = threading.RLock()
_REMINDER_THREAD_STARTED = False
_RESPOND: Callable[[str], None] | None = None

def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default

def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)

def _car_state() -> dict:
    default = {
        "windows": {"driver": False, "passenger": False, "rear_left": False, "rear_right": False},
        "cabin_light": False,
        "accessories_power": True,
    }
    with _LOCK:
        state = _read_json(CAR_FILE, default)
        if not isinstance(state, dict):
            state = default
        state.setdefault("windows", default["windows"].copy())
        for key, value in default["windows"].items():
            state["windows"].setdefault(key, value)
        state.setdefault("cabin_light", False)
        state.setdefault("accessories_power", True)
        return state

def _mpv(command: list, timeout: float = 1.0):
    if not MPV_SOCKET.exists():
        return None
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
            client.connect(str(MPV_SOCKET))
            client.sendall((json.dumps({"command": command}) + "\n").encode())
            data = b""
            while b"\n" not in data:
                chunk = client.recv(65536)
                if not chunk:
                    break
                data += chunk
            if not data:
                return None
            return json.loads(data.split(b"\n", 1)[0].decode("utf-8", "replace"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None

def _mounted_music_sources() -> list[Path]:
    """Return likely removable-media roots mounted by Raspberry Pi OS / desktop automounters."""
    roots: list[Path] = []
    candidates = [Path("/media") / os.environ.get("USER", ""), Path("/run/media") / os.environ.get("USER", ""), Path("/mnt")]
    for base in candidates:
        if not base.is_dir():
            continue
        try:
            for child in base.iterdir():
                if child.is_dir() and os.path.ismount(child):
                    roots.append(child.resolve())
        except OSError:
            continue
    # Some systems mount a USB volume directly below /media or /run/media.
    for base in (Path("/media"), Path("/run/media")):
        if base.is_dir():
            try:
                if os.path.ismount(base):
                    roots.append(base.resolve())
            except OSError:
                pass
    unique: list[Path] = []
    seen = set()
    for root in roots:
        key = str(root)
        if key not in seen:
            seen.add(key)
            unique.append(root)
    return unique


def _audio_tracks(root: Path) -> list[str]:
    try:
        return sorted(
            str(p) for p in root.rglob("*")
            if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS
        )
    except (OSError, PermissionError):
        return []


def _start_music(root: Path, command: str) -> str:
    player = shutil_which("mpv")
    if not player:
        return "پخش‌کننده ام‌پی‌وی نصب نیست. دستور نصب: sudo apt install mpv"
    tracks = _audio_tracks(root)
    if not tracks:
        return f"در «{root.name or root}» فایل موسیقی پیدا نکردم."
    try:
        MPV_SOCKET.unlink(missing_ok=True)
        launch = [player, "--no-video", "--force-window=no", "--idle=yes",
                  "--loop-playlist=inf", f"--input-ipc-server={MPV_SOCKET}"]
        if any(x in command for x in ("تصادفی", "شانسی")):
            launch.append("--shuffle")
        subprocess.Popen(
            [*launch, *tracks],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return f"پخش از «{root.name or root}» شروع شد؛ {len(tracks)} آهنگ پیدا کردم."
    except OSError as exc:
        return f"اجرای پخش‌کننده ناموفق بود: {exc}"

def _start_selected_tracks(tracks: list[str], label: str, command: str) -> str:
    player = shutil_which("mpv")
    if not player:
        return "پخش‌کننده ام‌پی‌وی نصب نیست. دستور نصب: sudo apt install mpv"
    if not tracks:
        return f"برای «{label}» آهنگی پیدا نکردم."
    try:
        MPV_SOCKET.unlink(missing_ok=True)
        launch = [player, "--no-video", "--force-window=no", "--idle=yes",
                  "--loop-playlist=inf", f"--input-ipc-server={MPV_SOCKET}"]
        if any(x in command for x in ("تصادفی", "شانسی")):
            launch.append("--shuffle")
        subprocess.Popen([*launch, *tracks], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return f"پخش «{label}» شروع شد؛ {len(tracks)} آهنگ پیدا کردم."
    except OSError as exc:
        return f"اجرای پخش‌کننده ناموفق بود: {exc}"


def _smart_music(command: str) -> str | None:
    if any(x in command for x in ("آهنگ بعدی", "آهنگ قبلی", "بعدی رو پخش", "قبلی رو پخش", "برو آهنگ بعد", "برو آهنگ قبل")):
        return None
    roots = [MUSIC_DIR, *_mounted_music_sources()]
    playlist = re.search(r"(?:پلی\s*لیست|لیست پخش)\s+(.+?)(?:\s+رو)?\s+پخش", command)
    if playlist:
        name = playlist.group(1).strip()
        folders = []
        for root in roots:
            try:
                folders.extend(p for p in root.rglob("*") if p.is_dir()
                               and name in p.name.casefold())
            except OSError:
                pass
        if folders:
            # Prefer the closest exact folder name over a broad partial match.
            folders.sort(key=lambda p: (p.name.casefold() != name, len(str(p))))
            if len(folders) > 1 and folders[0].name.casefold() != name and folders[0].name.casefold() == folders[1].name.casefold():
                return f"چند پلی‌لیست با نام «{name}» پیدا کردم؛ نام دقیق پوشه رو بگو."
            return _start_music(folders[0], command)
        return f"پلی‌لیست یا پوشه «{name}» رو پیدا نکردم."

    mood = None
    if any(x in command for x in ("غمگین", "احساسی", "دلگیر")):
        mood = ("غمگین", "احساسی", "sad", "melancholy", "slow")
    elif any(x in command for x in ("شاد", "انرژی", "انرژیک", "رقصی")):
        mood = ("شاد", "انرژی", "انرژیک", "happy", "dance", "party", "upbeat")
    if mood:
        tracks = [t for root in roots for t in _audio_tracks(root)
                  if any(tag in (Path(t).stem + " " + str(Path(t).parent)).casefold() for tag in mood)]
        return _start_selected_tracks(tracks, "آهنگ‌های " + mood[0], command)

    # Artist/title requests are matched against local filenames and parent folders.
    artist_match = re.search(r"(?:یه\s+)?آهنگ\s+(?:از\s+)?(.+?)(?:\s+رو)?\s+پخش\s+کن$", command)
    title_match = re.search(r"(?:آهنگ\s+)?(.+?)\s+(?:رو\s+)?پخش\s+کن$", command)
    query = None
    if artist_match:
        query = artist_match.group(1).strip()
    elif title_match and any(x in command for x in ("آهنگ", "شادمهر", "ابی", "معین")):
        query = title_match.group(1).strip()
    if query:
        # Strip generic lead-in words while preserving artist/title words.
        query = re.sub(r"^(?:یه|یک)\s+", "", query).strip()
        tracks = [t for root in roots for t in _audio_tracks(root)
                  if query.casefold() in (Path(t).stem + " " + str(Path(t).parent)).casefold()]
        if tracks:
            return _start_selected_tracks(tracks, query, command)
        return f"آهنگی با نام یا هنرمند «{query}» در فایل‌های محلی پیدا نکردم."
    return None


_PENDING_USB_SOURCES: list[Path] = []


def stop_music() -> bool:
    """Stop the MPV music player, if it is running."""
    result = _mpv(["quit"])
    try:
        MPV_SOCKET.unlink(missing_ok=True)
    except OSError:
        pass
    return result is not None


def _music(command: str) -> str | None:
    global _PENDING_USB_SOURCES
    smart = _smart_music(command)
    if smart is not None:
        return smart
    if _PENDING_USB_SOURCES:
        choice = re.search(r"(?:فلش|حافظه|گزینه)?\s*(اول|اولی|۱|1|دوم|دومی|۲|2|سوم|سومی|۳|3)", command)
        if choice and any(x in command for x in ("پخش", "فلش", "حافظه", "همون", "همان", "انتخاب")):
            index = {"اول": 0, "اولی": 0, "۱": 0, "1": 0,
                     "دوم": 1, "دومی": 1, "۲": 1, "2": 1,
                     "سوم": 2, "سومی": 2, "۳": 2, "3": 2}[choice.group(1)]
            sources = _PENDING_USB_SOURCES
            _PENDING_USB_SOURCES = []
            if index >= len(sources):
                return "این شماره بین فلش‌های متصل نیست."
            return _start_music(sources[index], command)

    if any(x in command for x in ("آهنگ بعدی", "بعدی رو پخش", "برو آهنگ بعد", "بعدی")):
        if _mpv(["playlist-next", "force"]) is None:
            return "پخش‌کننده موسیقی فعال نیست؛ اول بگو آهنگ پخش کن."
        return "آهنگ بعدی."
    if any(x in command for x in ("آهنگ قبلی", "قبلی رو پخش", "برو آهنگ قبل")):
        if _mpv(["playlist-prev", "force"]) is None:
            return "پخش‌کننده موسیقی فعال نیست."
        return "آهنگ قبلی."
    if any(x in command for x in ("صدا رو قطع", "بی صدا", "ساکت کن", "قطع صدا")):
        if _mpv(["set_property", "mute", True]) is None:
            return "پخش‌کننده موسیقی فعال نیست."
        return "صدای موسیقی قطع شد."
    if any(x in command for x in ("صدا رو وصل", "با صدا", "وصل صدا")):
        if _mpv(["set_property", "mute", False]) is None:
            return "پخش‌کننده موسیقی فعال نیست."
        return "صدا وصل شد."
    if any(x in command for x in ("صدا رو زیاد", "صدای بیشتر", "بلندتر")):
        result = _mpv(["get_property", "volume"])
        if not result or "data" not in result:
            return "پخش‌کننده موسیقی فعال نیست."
        _mpv(["set_property", "volume", min(100, float(result["data"]) + 10)])
        return "صدای موسیقی بیشتر شد."
    if any(x in command for x in ("صدا رو کم", "صدای کمتر", "آروم تر", "آرام تر")):
        result = _mpv(["get_property", "volume"])
        if not result or "data" not in result:
            return "پخش‌کننده موسیقی فعال نیست."
        _mpv(["set_property", "volume", max(0, float(result["data"]) - 10)])
        return "صدای موسیقی کمتر شد."
    if any(x in command for x in ("مکث کن", "موسیقی رو متوقف", "آهنگ رو متوقف", "پخش رو متوقف", "توقف موسیقی", "آهنگ رو نگه دار")):
        if _mpv(["set_property", "pause", True]) is None:
            return "پخش‌کننده موسیقی فعال نیست."
        return "موسیقی مکث شد."
    if any(x in command for x in ("ادامه بده", "ادامه پخش", "پخش رو ادامه", "آهنگ رو ادامه")):
        if _mpv(["set_property", "pause", False]) is None:
            return "پخش‌کننده موسیقی فعال نیست."
        return "ادامه می‌دم."

    wants_usb = any(x in command for x in ("از فلش", "از usb", "از یو اس بی", "از حافظه", "فلش پخش", "فلش رو پخش"))
    folder_match = re.search(r"از پوشه\s+(.+?)\s+(?:پخش کن|آهنگ پخش کن|موسیقی پخش کن)$", command)
    explicit_play = any(x in command for x in (
        "آهنگ پخش کن", "آهنگ تصادفی پخش", "آهنگ شانسی پخش", "موسیقی پخش کن",
        "موزیک پخش کن", "آهنگ ها رو پخش", "آهنگهای پوشه", "موسیقی رو پخش",
        "از فلش", "از usb", "از یو اس بی", "از حافظه", "از پوشه",
    ))
    if explicit_play:
        if _mpv(["get_property", "pause"]) is not None and not (wants_usb or folder_match):
            _mpv(["set_property", "pause", False])
            return "پخش موسیقی ادامه پیدا کرد."

        target: Path | None = None
        if folder_match:
            requested = folder_match.group(1).strip().strip("\"'")
            candidate = Path(requested).expanduser()
            if candidate.is_dir():
                target = candidate
            else:
                search_roots = [MUSIC_DIR, *_mounted_music_sources()]
                matches = []
                for root in search_roots:
                    try:
                        matches.extend(p for p in root.rglob("*") if p.is_dir() and p.name.casefold() == requested.casefold())
                    except OSError:
                        continue
                if len(matches) == 1:
                    target = matches[0]
                elif len(matches) > 1:
                    return f"چند پوشه با نام «{requested}» پیدا کردم؛ مسیر دقیقش رو بگو."
                else:
                    return f"پوشه «{requested}» رو پیدا نکردم."
        elif wants_usb:
            sources = _mounted_music_sources()
            if not sources:
                return "فلشِ متصل و قابل‌دسترسی پیدا نکردم. فلش رو وصل کن و چند لحظه صبر کن تا سوار بشه."
            if len(sources) > 1:
                _PENDING_USB_SOURCES = sources
                names = "؛ ".join(f"فلش {i + 1}: {p.name or p}" for i, p in enumerate(sources[:3]))
                return "بیش از یک حافظه متصل پیدا کردم: " + names + ". بگو فلش اول، دوم یا سوم."
            target = sources[0]
        else:
            target = MUSIC_DIR

        if target is None or not target.is_dir():
            return f"پوشه موسیقی پیدا نشد: {target or MUSIC_DIR}"
        return _start_music(target, command)

    if any(x in command for x in ("اسم آهنگ", "نام آهنگ", "چه آهنگی پخش")):
        result = _mpv(["get_property", "media-title"])
        return f"الان در حال پخش: {result.get('data')}" if result and result.get("data") else "فعلاً آهنگی در حال پخش نیست."
    if any(x in command for x in ("موسیقی رو ببند", "پخش کننده رو ببند", "پخش‌کننده رو ببند")):
        if _mpv(["quit"]) is None:
            return "پخش‌کننده فعال نیست."
        return "پخش‌کننده موسیقی بسته شد."
    return None

def shutil_which(name: str):
    import shutil
    return shutil.which(name)

def _car(command: str) -> str | None:
    state = _car_state()
    windows = state["windows"]
    side_patterns = {
        "driver": ("راننده",),
        "passenger": ("شاگرد", "سرنشین جلو"),
        "rear_left": ("عقب چپ", "عقب سمت چپ"),
        "rear_right": ("عقب راست", "عقب سمت راست"),
    }
    action = None
    if any(x in command for x in ("شیشه ها رو پایین", "همه شیشه ها پایین", "همه شیشه ها رو باز")):
        for key in windows: windows[key] = True
        action = "فرمان پایین‌دادن همه شیشه‌ها در شبیه‌ساز ثبت شد."
    elif any(x in command for x in ("همه شیشه ها رو ببند", "شیشه ها رو بالا", "همه شیشه ها بالا")):
        for key in windows: windows[key] = False
        action = "فرمان بالابردن همه شیشه‌ها در شبیه‌ساز ثبت شد."
    elif "شیشه" in command and any(x in command for x in ("پایین", "باز کن", "بازکن", "بالا", "ببند")):
        selected = next((key for key, terms in side_patterns.items() if any(term in command for term in terms)), None)
        if selected is None:
            return "کدوم شیشه؟ راننده، شاگرد، عقب چپ یا عقب راست؟"
        opened = any(x in command for x in ("پایین", "باز کن", "بازکن"))
        windows[selected] = opened
        side = {"driver": "راننده", "passenger": "شاگرد", "rear_left": "عقب چپ", "rear_right": "عقب راست"}[selected]
        action = f"فرمان {'پایین‌دادن' if opened else 'بالابردن'} شیشه {side} در شبیه‌ساز ثبت شد."
    elif any(x in command for x in ("چراغ داخل رو روشن", "چراغ کابین رو روشن", "چراغ سقف رو روشن")):
        state["cabin_light"] = True
        action = "چراغ کابین در شبیه‌ساز روشن شد."
    elif any(x in command for x in ("چراغ داخل رو خاموش", "چراغ کابین رو خاموش", "چراغ سقف رو خاموش")):
        state["cabin_light"] = False
        action = "چراغ کابین در شبیه‌ساز خاموش شد."
    elif any(x in command for x in ("برق تجهیزات رو قطع", "برق لوازم رو قطع")):
        state["accessories_power"] = False
        action = "فرمان قطع برق تجهیزات جانبی در شبیه‌ساز ثبت شد."
    elif any(x in command for x in ("برق تجهیزات رو وصل", "برق لوازم رو وصل")):
        state["accessories_power"] = True
        action = "فرمان وصل برق تجهیزات جانبی در شبیه‌ساز ثبت شد."
    elif any(x in command for x in ("تست رله", "رله ها رو تست", "رله ها را تست")):
        return "تست شبیه‌سازی رله‌ها انجام شد؛ هیچ پایه GPIO یا رله واقعی فعال نشد."
    elif any(x in command for x in ("وضعیت شیشه", "وضعیت تجهیزات خودرو", "وضعیت خودرو", "وضعیت رله")):
        pass
    else:
        return None

    with _LOCK:
        _write_json(CAR_FILE, state)
    if any(x in command for x in ("وضعیت شیشه", "وضعیت تجهیزات خودرو", "وضعیت خودرو", "وضعیت رله")):
        w = windows
        return ("وضعیت شبیه‌ساز خودرو: "
                f"شیشه راننده {'باز' if w['driver'] else 'بسته'}؛ شاگرد {'باز' if w['passenger'] else 'بسته'}؛ "
                f"عقب چپ {'باز' if w['rear_left'] else 'بسته'}؛ عقب راست {'باز' if w['rear_right'] else 'بسته'}؛ "
                f"چراغ کابین {'روشن' if state['cabin_light'] else 'خاموش'}؛ "
                f"برق تجهیزات {'وصل' if state['accessories_power'] else 'قطع'}. همه وضعیت‌ها شبیه‌سازی هستند.")
    return action + " (فقط شبیه‌سازی؛ سخت‌افزار واقعی کنترل نمی‌شود.)"

def _decode_header(value: str) -> str:
    parts = email.header.decode_header(value or "")
    return " ".join(
        (part.decode(enc or "utf-8", "replace") if isinstance(part, bytes) else part)
        for part, enc in parts
    ).strip()


_EMAIL_MARK_PENDING = False


def _email_connection():
    host = os.environ.get("ADA_EMAIL_IMAP_HOST", "imap.gmail.com")
    user = os.environ.get("ADA_EMAIL_USER", "")
    password = os.environ.get("ADA_EMAIL_APP_PASSWORD", "")
    if not user or not password:
        raise RuntimeError("تنظیمات Gmail کامل نیست؛ فایل credentials.env را بررسی کن.")
    client = imaplib.IMAP4_SSL(host, timeout=12)
    client.login(user, password)
    return client


def _email_mark_all(respond: Callable[[str], None]) -> None:
    client = None
    try:
        client = _email_connection()
        status, _ = client.select("INBOX", readonly=False)
        if status != "OK":
            respond("به صندوق ورودی دسترسی پیدا نکردم.")
            return
        status, data = client.search(None, "UNSEEN")
        ids = data[0].split() if status == "OK" and data and data[0] else []
        if not ids:
            respond("ایمیل خوانده‌نشده‌ای در صندوق ورودی نیست.")
            return
        status, _ = client.store(",".join(x.decode() for x in ids), "+FLAGS", "\\Seen")
        respond(f"{len(ids)} ایمیل صندوق ورودی به‌عنوان خوانده‌شده علامت خورد." if status == "OK"
                else "علامت‌گذاری ایمیل‌ها ناموفق بود.")
    except (OSError, imaplib.IMAP4.error, TimeoutError, RuntimeError) as exc:
        respond(f"علامت‌گذاری ایمیل‌ها ناموفق بود: {exc}")
    finally:
        if client is not None:
            try: client.logout()
            except Exception: pass


def _email_body(msg) -> str:
    chunks = []
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        if part.get_content_type() != "text/plain" or part.get_content_disposition() == "attachment":
            continue
        payload = part.get_payload(decode=True)
        if payload:
            charset = part.get_content_charset() or "utf-8"
            chunks.append(payload.decode(charset, "replace"))
        if chunks:
            break
    body = re.sub(r"\s+", " ", " ".join(chunks))
    return body.strip()[:500]


def _email_search(query: str, respond: Callable[[str], None]) -> None:
    client = None
    try:
        client = _email_connection()
        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            respond("به صندوق ورودی دسترسی پیدا نکردم.")
            return
        # IMAP quoted-string escaping; search is limited to the INBOX and does not mark messages read.
        safe = query.replace("\\", "\\\\").replace('"', '\\"')
        status, data = client.search(None, "TEXT", f'"{safe}"')
        ids = data[0].split() if status == "OK" and data and data[0] else []
        if not ids:
            respond(f"ایمیلی شامل «{query}» در صندوق ورودی پیدا نکردم.")
            return
        summaries = []
        for msg_id in ids[-5:][::-1]:
            status, payload = client.fetch(msg_id, "(BODY.PEEK[])")
            if status != "OK" or not payload or not isinstance(payload[0], tuple):
                continue
            msg = email.message_from_bytes(payload[0][1])
            sender_name, sender_addr = parseaddr(_decode_header(msg.get("From", "")))
            sender = sender_name or sender_addr or "فرستنده نامشخص"
            subject = _decode_header(msg.get("Subject", "")) or "بدون موضوع"
            body = _email_body(msg)
            summaries.append(f"از {sender}، موضوع {subject}. {body[:180]}")
        respond(f"{len(ids)} ایمیل شامل «{query}» پیدا کردم. " + "؛ ".join(summaries))
    except (OSError, imaplib.IMAP4.error, TimeoutError, RuntimeError) as exc:
        respond(f"جست‌وجوی ایمیل ناموفق بود: {exc}")
    finally:
        if client is not None:
            try: client.logout()
            except Exception: pass

def _email_check(respond: Callable[[str], None]) -> None:
    host = os.environ.get("ADA_EMAIL_IMAP_HOST", "imap.gmail.com")
    user = os.environ.get("ADA_EMAIL_USER", "")
    password = os.environ.get("ADA_EMAIL_APP_PASSWORD", "")
    if not user or not password:
        respond("برای بررسی ایمیل، هنوز اتصال ایمیل تنظیم نشده. نام کاربری و رمز مخصوص برنامه را در متغیرهای محیطی آدا تنظیم کن؛ رمز اصلی ایمیل را در کد قرار نده.")
        return
    client = None
    try:
        client = imaplib.IMAP4_SSL(host, timeout=8)
        client.login(user, password)
        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            respond("به صندوق ورودی دسترسی پیدا نکردم.")
            return
        status, data = client.search(None, "UNSEEN")
        ids = data[0].split() if status == "OK" and data and data[0] else []
        if not ids:
            respond("ایمیل خوانده‌نشده جدیدی نداری.")
            return
        summaries = []
        for msg_id in ids[-5:][::-1]:
            status, payload = client.fetch(msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if status != "OK" or not payload or not isinstance(payload[0], tuple):
                continue
            msg = email.message_from_bytes(payload[0][1])
            sender_name, sender_addr = parseaddr(_decode_header(msg.get("From", "")))
            sender = sender_name or sender_addr or "فرستنده نامشخص"
            subject = _decode_header(msg.get("Subject", "")) or "بدون موضوع"
            summaries.append(f"{sender}: {subject}")
        respond(f"{len(ids)} ایمیل خوانده‌نشده داری. " + ("؛ ".join(summaries) if summaries else "موضوع ایمیل‌ها قابل خواندن نبود."))
    except (OSError, imaplib.IMAP4.error, TimeoutError) as exc:
        respond(f"بررسی ایمیل ناموفق بود؛ اتصال یا تنظیمات حساب را بررسی کن. {type(exc).__name__}")
    finally:
        if client is not None:
            try: client.logout()
            except Exception: pass

def _notes(command: str) -> str | None:
    if any(x in command for x in ("آخرین یادداشت", "یادداشتم رو بخون", "یادداشت هام")):
        notes = _read_json(NOTES_FILE, [])
        return "آخرین یادداشتت: " + notes[-1]["text"] if notes else "هنوز یادداشتی ذخیره نکردی."
    match = re.match(r"^(?:یه )?(?:یادداشت جدید|یادداشت کن|ثبت یادداشت|یادداشت)(?: رو)?\s*(?:کن|بزن|ثبت کن)?\s+(.+)$", command)
    if match:
        note = match.group(1).strip()
        with _LOCK:
            notes = _read_json(NOTES_FILE, [])
            notes.append({"text": note, "created": time.time()})
            _write_json(NOTES_FILE, notes[-200:])
        return "یادداشت ذخیره شد."
    return None

def _reminder(command: str) -> str | None:
    match = re.match(r"^یادآوری کن\s+(.+?)\s+(?:در|بعد از)\s+(\d+)\s+دقیقه$", command)
    if match:
        message, minutes = match.group(1).strip(), int(match.group(2))
        due = time.time() + minutes * 60
        with _LOCK:
            items = _read_json(REMINDERS_FILE, [])
            items.append({"text": message, "due": due, "done": False})
            _write_json(REMINDERS_FILE, items[-200:])
        return f"باشه، {minutes} دقیقه دیگه یادت می‌اندازم: {message}"
    match = re.match(r"^یادآوری کن\s+(.+?)\s+ساعت\s+(\d{1,2})[ :٫](\d{2})$", command)
    if match:
        message, hour, minute = match.group(1).strip(), int(match.group(2)), int(match.group(3))
        if hour > 23 or minute > 59:
            return "ساعت یادآوری معتبر نیست."
        now = time.localtime()
        due = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, hour, minute, 0, now.tm_wday, now.tm_yday, now.tm_isdst))
        if due <= time.time(): due += 86400
        with _LOCK:
            items = _read_json(REMINDERS_FILE, [])
            items.append({"text": message, "due": due, "done": False})
            _write_json(REMINDERS_FILE, items[-200:])
        return f"یادآوری برای ساعت {hour:02d}:{minute:02d} ثبت شد."
    if any(x in command for x in ("یادآوری هام", "یادآوری های من", "چه یادآوری")):
        items = [x for x in _read_json(REMINDERS_FILE, []) if not x.get("done")]
        if not items: return "یادآوری فعالی نداری."
        items.sort(key=lambda x: x["due"])
        return "یادآوری‌های فعال: " + "؛ ".join(x["text"] for x in items[:5])
    return None

def _agenda(command: str) -> str | None:
    match = re.match(r"^(?:قرار ثبت کن|یه قرار ثبت کن)\s+(.+?)\s+ساعت\s+(\d{1,2})[ :٫](\d{2})$", command)
    if match:
        title, hour, minute = match.group(1).strip(), int(match.group(2)), int(match.group(3))
        if hour > 23 or minute > 59:
            return "ساعت قرار معتبر نیست."
        now = time.localtime()
        due = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, hour, minute, 0, now.tm_wday, now.tm_yday, now.tm_isdst))
        if due <= time.time(): due += 86400
        with _LOCK:
            items = _read_json(AGENDA_FILE, [])
            items.append({"title": title, "when": due})
            _write_json(AGENDA_FILE, items[-300:])
        return f"قرار «{title}» برای ساعت {hour:02d}:{minute:02d} ثبت شد."
    if any(x in command for x in ("امروز چه برنامه", "برنامه امروز", "قرارهای امروز", "امروز چه قراری")):
        now = time.localtime()
        start = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 0, 0, 0, now.tm_wday, now.tm_yday, now.tm_isdst))
        end = start + 86400
        items = [x for x in _read_json(AGENDA_FILE, []) if start <= float(x.get("when", 0)) < end]
        items.sort(key=lambda x: x["when"])
        if not items:
            return "برای امروز قراری ثبت نکردی."
        return "برنامه امروز: " + "؛ ".join(
            time.strftime("%H:%M", time.localtime(x["when"])) + " " + x["title"] for x in items[:8]
        )
    return None

def start_background(respond: Callable[[str], None]) -> None:
    global _REMINDER_THREAD_STARTED, _RESPOND
    _RESPOND = respond
    if _REMINDER_THREAD_STARTED:
        return
    def watch():
        while True:
            time.sleep(5)
            now = time.time()
            due_items = []
            with _LOCK:
                items = _read_json(REMINDERS_FILE, [])
                changed = False
                for item in items:
                    if not item.get("done") and float(item.get("due", 0)) <= now:
                        item["done"] = True
                        due_items.append(item.get("text", "یادآوری"))
                        changed = True
                if changed: _write_json(REMINDERS_FILE, items)
            if _RESPOND:
                for item in due_items:
                    _RESPOND("آدا: یادآوری؛ " + item)
    threading.Thread(target=watch, name="ada-reminders", daemon=True).start()
    _REMINDER_THREAD_STARTED = True

def handle(command: str, respond: Callable[[str], None] | None = None) -> str | None:
    """Return a spoken response for a supported feature, or None if unhandled."""
    command = " ".join(command.strip().replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ").split()).lower()
    command = command.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    result = _music(command)
    if result is not None: return result
    result = _car(command)
    if result is not None: return result
    result = _notes(command)
    if result is not None: return result
    result = _reminder(command)
    if result is not None: return result
    result = _agenda(command)
    if result is not None: return result
    global _EMAIL_MARK_PENDING
    if _EMAIL_MARK_PENDING:
        if any(x in command for x in ("بله", "آره", "تایید", "تأیید", "انجام بده", "تایید می کنم")):
            _EMAIL_MARK_PENDING = False
            if respond:
                threading.Thread(target=_email_mark_all, args=(respond,), name="ada-email-mark-read", daemon=True).start()
                return "باشه؛ دارم همه ایمیل‌های خوانده‌نشده صندوق ورودی رو خوانده‌شده می‌کنم."
            return "برای این کار حالت زنده باید فعال باشد."
        if any(x in command for x in ("نه", "لغو", "بیخیال", "بی خیال")):
            _EMAIL_MARK_PENDING = False
            return "عملیات لغو شد."
        return "برای علامت‌گذاری همه ایمیل‌ها بگو بله یا لغو."

    if (("همه" in command and "ایمیل" in command and ("خوانده شده" in command or "علامت بزن" in command))
            or any(x in command for x in ("ایمیل ها رو خوانده شده کن", "همه ایمیل ها رو بخونده شده"))):
        _EMAIL_MARK_PENDING = True
        return "این کار وضعیت همه ایمیل‌های خوانده‌نشده صندوق ورودی رو تغییر می‌ده. مطمئنی؟ بگو بله یا لغو."

    search_match = re.search(r"ایمیل.*?(?:درباره|حاوی|با عبارت|شامل|که توش|که داخلش)\s+(.+)$", command)
    if search_match:
        query = search_match.group(1).strip().strip('"')
        if respond and query:
            threading.Thread(target=_email_search, args=(query, respond), name="ada-email-search", daemon=True).start()
            return f"دارم ایمیل‌های شامل «{query}» رو جست‌وجو می‌کنم."
        return "برای جست‌وجوی ایمیل باید حالت زنده فعال باشد."
    if any(x in command for x in ("ایمیل جدید", "ایمیل هام رو چک", "ایمیل ها رو بررسی", "ایمیل های من", "صندوق ایمیل")):
        if respond:
            threading.Thread(target=_email_check, args=(respond,), name="ada-email-check", daemon=True).start()
            return "دارم صندوق ایمیلت رو بررسی می‌کنم."
        return "برای بررسی ایمیل باید حالت زنده فعال باشد."
    if any(x in command for x in ("راهنمای موسیقی", "راهنمای خودرو", "راهنمای یادداشت", "راهنمای دستیار شخصی")):
        return ("فرمان‌های جدید: آهنگ پخش کن، مکث کن، ادامه بده، آهنگ بعدی یا قبلی، صدا رو زیاد یا کم کن؛ "
                "شیشه راننده رو پایین یا بالا بده، چراغ کابین رو روشن یا خاموش کن، وضعیت تجهیزات خودرو؛ "
                "یادداشت کن ...؛ یادآوری کن ... در ۵ دقیقه؛ قرار ثبت کن ... ساعت ۱۸:۳۰؛ امروز چه برنامه‌ای دارم؛ ایمیل جدید دارم؟")
    return None
