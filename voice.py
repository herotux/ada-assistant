#!/usr/bin/env python3
"""ADA always-listening, offline voice commands for Raspberry Pi OS."""
from __future__ import annotations
import array, json, math, os, re, shutil, signal, struct, subprocess, tempfile, time, wave, threading, sys, queue
import datetime, platform, random, socket, urllib.parse, urllib.request
from pathlib import Path

try:
    from voice import features as _features
except ImportError:
    _features = None

try:
    from voice import identity as _identity
except ImportError:
    _identity = None

try:
    from voice import wakeword as _wakeword
except ImportError:
    _wakeword = None

try:
    from voice import openwakeword_backend as _openwakeword_backend
except ImportError:
    _openwakeword_backend = None

from collections import deque

from voice.live_state import WakeAudioBuffer as _WakeAudioBuffer
from voice.live_state import capture_mode as _live_capture_mode
from voice.live_state import classify_utterance as _classify_utterance
from voice import phone_audio as _phone_audio
from voice import settings as _settings

try:
    from voice.tts_tiny_ava import speak as _tts_speak, warmup as _tts_warmup
except ImportError:
    _tts_speak = None
    _tts_warmup = None

_TTS_QUEUE = queue.Queue()
_TTS_WORKER_STARTED = False
_TTS_WORKER_LOCK = threading.Lock()
_TTS_ACTIVE = threading.Event()
_TTS_QUEUE_LOCK = threading.Lock()

def _tts_worker() -> None:
    # Load ONNX sessions before the first user request, without blocking ASR.
    if _tts_warmup is not None:
        try:
            _tts_warmup()
        except Exception as exc:
            print(f"آدا: آماده‌سازی موتور گفتار ناموفق بود: {exc}", file=sys.stderr)
    while True:
        message = _TTS_QUEUE.get()
        try:
            if _tts_speak is not None:
                _tts_speak(message)
        except Exception as exc:
            print(f"آدا: خطای پخش گفتار: {exc}", file=sys.stderr)
        finally:
            _TTS_QUEUE.task_done()
            # Keep the microphone muted through the playback tail so the
            # recognizer cannot transcribe ADA's own voice or room echo.
            if _TTS_QUEUE.empty():
                time.sleep(float(_settings.load_settings().get("tts_guard", os.environ.get("ADA_TTS_MIC_GUARD", "0.45"))))
                with _TTS_QUEUE_LOCK:
                    if _TTS_QUEUE.empty():
                        _TTS_ACTIVE.clear()

def _start_tts_worker() -> None:
    global _TTS_WORKER_STARTED
    if _tts_speak is None:
        return
    with _TTS_WORKER_LOCK:
        if not _TTS_WORKER_STARTED:
            threading.Thread(target=_tts_worker, name="ada-tts", daemon=True).start()
            _TTS_WORKER_STARTED = True


WAKE_PHRASES = (
    "بله، در خدمتم.",
    "بفرمایید، گوش می‌کنم.",
    "چشم، آماده‌ام.",
    "حتماً، بفرمایید.",
    "با کمال میل، بفرمایید.",
    "در خدمتم، چه کاری دارید؟",
    "بله، می‌شنوم.",
    "بفرمایید، آماده‌ام کمک کنم.",
    "چشم، گوشم با شماست.",
    "بله، بفرمایید.",
    "آماده‌ام، بفرمایید.",
    "چه کمکی از دستم برمیاد؟",
    "بله، همراه شما هستم.",
    "حتماً، گوش می‌کنم.",
    "در خدمت شما هستم.",
    "بفرمایید، توجه‌ام با شماست.",
    "چشم، بفرمایید.",
    "بله، بگید.",
    "آماده‌ام؛ بفرمایید.",
    "با اشتیاق گوش می‌کنم.",
    "بفرمایید، در خدمتم.",
    "حتماً، بگید چه کاری انجام بدم.",
    "بله، منتظرتونم.",
    "گوش می‌کنم، بفرمایید.",
    "چشم، چه کمکی می‌تونم بکنم؟",
    "بله، آماده‌ام.",
    "بفرمایید، چه کاری دارید؟",
    "در کنار شما هستم، بفرمایید.",
    "حتماً، بفرمایید تا انجام بدم.",
    "بله، صداتون رو می‌شنوم.",
    "چشم، بگید.",
    "با کمال میل همراهی می‌کنم.",
    "بفرمایید، شروع کنیم.",
    "آماده‌ام بهتون کمک کنم.",
    "بله، بفرمایید تا پیگیری کنم.",
    "گوش به فرمانم، بفرمایید.",
    "حتماً، در خدمتم.",
    "بله، چه کاری براتون انجام بدم؟",
    "بفرمایید، من گوش می‌کنم.",
    "چشم، بفرمایید ببینم چه کاری دارین.",
    "آماده‌ام، بگید.",
    "بله، با شما هستم.",
    "هر کاری باشه، تا جایی که بتونم انجام می‌دم.",
    "بفرمایید، در چه موردی کمک کنم؟",
    "حتماً، بگید تا بررسی کنم.",
    "چشم، همراهتونم.",
    "بله، بفرمایید تا شروع کنیم.",
    "در خدمتم؛ چه دستوری دارین؟",
    "بفرمایید، توجه می‌کنم.",
    "آماده‌ام، چه کاری مدنظرتونه؟",
    "بله، بگید تا انجامش بدیم.",
    "با افتخار، بفرمایید.",
    "چشم، منتظر فرمان شما هستم.",
    "بفرمایید، من آماده‌ام.",
    "حتماً، در چه زمینه‌ای کمک کنم؟",
    "بله، بگید چه نیازی دارین.",
    "گوش می‌دم، بفرمایید.",
    "چشم، هر طور مایلید.",
    "بله، همراهتونم؛ بفرمایید.",
    "آماده‌ام، از کجا شروع کنیم؟",
    "بفرمایید، چه کمکی لازم دارین؟",
    "حتماً، در خدمتم.",
    "بله، بفرمایید تا رسیدگی کنم.",
    "چشم، بگید تا انجام بدم.",
    "با کمال میل، گوش می‌کنم.",
    "بله، حواسم به شماست.",
    "بفرمایید، من اینجام.",
    "آماده‌ام، بفرمایید چه کاری انجام بدم.",
    "حتماً، بفرمایید تا پیگیری کنم.",
    "چشم، در خدمتتونم.",
    "بله، بگید تا کمکتون کنم.",
    "بفرمایید، شنونده‌ام.",
    "آماده‌ام؛ چه چیزی لازم دارین؟",
    "حتماً، با شما هستم.",
    "بله، بفرمایید، می‌شنوم.",
    "چشم، بفرمایید تا بررسیش کنم.",
    "در خدمتم، بگید.",
    "بفرمایید، از من چه کاری برمیاد؟",
    "آماده‌ام، بگید چه خبر شده.",
    "حتماً، گوشم با شماست.",
    "بله، بفرمایید تا همراهی کنم.",
    "چشم، هر کمکی لازم باشه انجام می‌دم.",
    "بفرمایید، منتظرم.",
    "با کمال میل، چه کاری دارید؟",
    "بله، آماده شنیدن هستم.",
    "چشم، بگید از کجا شروع کنیم.",
    "در خدمتم؛ بفرمایید.",
    "بله، هر زمان آماده‌اید بفرمایید.",
    "حتماً، بگید تا راهنمایی کنم.",
    "بفرمایید، با دقت گوش می‌کنم.",
    "چشم، آماده انجامش هستم.",
    "بله، بگید چه چیزی مدنظرتونه.",
    "من آماده‌ام، بفرمایید.",
    "حتماً، بفرمایید تا ببینیم.",
    "چشم، در چه موردی همراهتون باشم؟",
    "بله، گوش می‌کنم؛ بفرمایید.",
    "بفرمایید، هر کمکی بتونم انجام می‌دم.",
    "آماده‌ام، بگید چه کاری پیش اومده.",
    "حتماً، بفرمایید تا بررسی کنیم.",
    "چشم، در خدمت شما هستم.",
    "بله، بفرمایید تا انجامش بدم.",
    "گوش می‌کنم، چه کاری دارید؟",
    "آماده‌ام، بفرمایید عزیزم.",
    "بله، بگید تا در کنارتون باشم.",
    "حتماً، من آماده‌ام.",
    "بفرمایید، چه چیزی رو پیگیری کنیم؟",
    "چشم، با دقت گوش می‌دم.",
    "در خدمتم، بفرمایید چه نیاز دارید؟",
    "بله، بگید تا شروع کنم.",
    "آماده‌ام همراهی‌تون کنم.",
    "حتماً، بفرمایید؛ گوش می‌کنم.",
    "چشم، بفرمایید تا کمکتون کنم.",
    "بله، چه کاری از من ساخته‌ست؟",
    "در خدمتم؛ بگید چه کاری دارید.",
    "بفرمایید، آماده شنیدن درخواستتونم.",
    "حتماً، بگید تا انجامش بدم.",
    "چشم، بفرمایید؛ در خدمتم.",
)
_LAST_WAKE_PHRASE = ""


def _play_wake_chime(profile_name: str = "") -> None:
    """Greet the recognized profile by name, with a varied acknowledgement."""
    global _LAST_WAKE_PHRASE
    choices = [phrase for phrase in WAKE_PHRASES if phrase != _LAST_WAKE_PHRASE]
    phrase = random.choice(choices or list(WAKE_PHRASES))
    _LAST_WAKE_PHRASE = phrase
    greeting = f"سلام {profile_name}، " if profile_name else ""
    _respond("آدا: " + greeting + phrase)


ROOT = Path(__file__).resolve().parent

# Use the isolated TTS environment created by install-voice.sh when launched
# with the system interpreter; this keeps Debian's externally-managed Python intact.
_VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
if (_VENV_PYTHON.is_file() and sys.prefix == sys.base_prefix
        and os.environ.get("ADA_USE_SYSTEM_PYTHON") != "1"):
    os.execv(str(_VENV_PYTHON), [str(_VENV_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]])
MODEL_DIR = ROOT / "third_party/tinyasr/models"
MODEL = MODEL_DIR / "en-fa.tzf"
VAD = MODEL_DIR / "silero_vad.onnx"
LID = MODEL_DIR / "tinylid.bin"  # Used only by the optional push-to-talk recognizer.
RECOGNIZER = ROOT / "build/ada-recognize"
LIVE_RECOGNIZER = ROOT / "build/ada-recognize-live"
RECORD_SECONDS = int(os.environ.get("ADA_RECORD_SECONDS", "8"))
RECORD_RATE = 48000
ASR_RATE = 16000
OPEN_TERMINAL = {
    "ترمینال رو باز کن", "ترمینال را باز کن", "ترمینال باز کن",
    "ترمینال رو بازکن", "ترمینال را بازکن",
    "خط فرمان", "خط فرمان رو باز کن", "خط فرمان را باز کن",
    "خط فرمان باز کن", "خط فرمان رو بازکن", "خط فرمان را بازکن",
}
EXIT = {"خروج", "تمام", "پایان", "exit", "quit"}

def _respond(message: str) -> None:
    print(message)
    spoken = message.removeprefix("آدا:").strip()
    if _tts_speak is not None and spoken and _settings.load_settings().get("tts_enabled", True):
        _start_tts_worker()
        # Mute ASR before the queued response can reach the speaker.
        with _TTS_QUEUE_LOCK:
            _TTS_ACTIVE.set()
            _TTS_QUEUE.put(spoken)

def normalize(value: str) -> str:
    value = value.strip().replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ")
    value = re.sub(r"[،؛,.!?؟:]+", " ", value)
    return " ".join(value.split()).lower()

def record_audio(destination: Path) -> bool:
    recorder = shutil.which("pw-record")
    if not recorder:
        print("آدا: دستور pw-record پیدا نشد؛ بسته pipewire-bin را نصب کن.")
        return False

    cmd = [recorder, "--rate", str(RECORD_RATE), "--channels", "1",
           "--format", "s16", str(destination)]
    try:
        process = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, text=True
        )
        time.sleep(RECORD_SECONDS)
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
        try:
            _, error = process.communicate(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            _, error = process.communicate()
            print("آدا: ضبط‌کننده به‌موقع متوقف نشد.")
            return False

        if process.returncode not in (0, 1):
            detail = (error or "").strip()
            print("آدا: ضبط صدا ناموفق بود." + (f" {detail}" if detail else ""))
            return False
        if not destination.exists() or destination.stat().st_size <= 44:
            print("آدا: فایل ضبط‌شده خالی یا ناقص است.")
            return False
        return True
    except OSError as exc:
        print(f"آدا: اجرای ضبط‌کننده ناموفق بود: {exc}")
        return False

def _downsample_coefficients(taps: int = 63) -> list[float]:
    # Windowed-sinc low-pass filter before 3:1 decimation (48 kHz -> 16 kHz).
    if taps % 2 == 0:
        raise ValueError("Filter tap count must be odd.")
    midpoint = taps // 2
    cutoff = 1.0 / 6.0
    coeffs = []
    for index in range(taps):
        offset = index - midpoint
        sinc = (2.0 * cutoff if offset == 0 else
                math.sin(2.0 * math.pi * cutoff * offset) / (math.pi * offset))
        window = 0.5 - 0.5 * math.cos(2.0 * math.pi * index / (taps - 1))
        coeffs.append(sinc * window)
    scale = sum(coeffs)
    return [value / scale for value in coeffs]

def wav_to_float32(source: Path, destination: Path) -> None:
    with wave.open(str(source), "rb") as wav:
        if (wav.getnchannels() != 1 or wav.getsampwidth() != 2 or
                wav.getframerate() != RECORD_RATE):
            raise ValueError("ضبط باید PCM تک‌کاناله، 16-bit و 48000Hz باشد.")
        samples = array.array("h", wav.readframes(wav.getnframes()))

    if os.sys.byteorder != "little":
        samples.byteswap()

    coeffs = _downsample_coefficients()
    midpoint = len(coeffs) // 2
    output_count = (len(samples) + 2) // 3

    with destination.open("wb") as raw:
        for start in range(0, output_count, 2048):
            floats = []
            end = min(start + 2048, output_count)
            for output_index in range(start, end):
                center = output_index * 3
                total = 0.0
                for tap, coefficient in enumerate(coeffs):
                    sample_index = center + tap - midpoint
                    if 0 <= sample_index < len(samples):
                        total += samples[sample_index] * coefficient
                floats.append(total / 32768.0)
            raw.write(struct.pack("<" + "f" * len(floats), *floats))

def transcribe(wav_path: Path) -> str:
    with tempfile.TemporaryDirectory(prefix="ada-") as temp:
        raw_path = Path(temp) / "audio.f32"
        wav_to_float32(wav_path, raw_path)
        result = subprocess.run(
            [str(RECOGNIZER), str(MODEL), str(VAD), str(LID), str(raw_path)],
            check=True, capture_output=True, text=True,
            encoding="utf-8", errors="replace"
        )
        words = []
        for line in result.stdout.splitlines():
            try: payload = json.loads(line)
            except json.JSONDecodeError: continue
            if isinstance(payload, list):
                words.extend(item.get("text", "") for item in payload if isinstance(item, dict))
        return " ".join(word.strip() for word in words if word.strip()).strip()

def _system_status() -> str:
    lines = []
    try:
        load = os.getloadavg()
        lines.append(f"بار پردازنده: {load[0]:.2f}")
    except (OSError, AttributeError):
        pass
    temp_path = Path("/sys/class/thermal/thermal_zone0/temp")
    try:
        cpu_temp = int(temp_path.read_text().strip()) / 1000
        lines.append(f"دمای پردازنده: {cpu_temp:.1f} درجه")
    except (OSError, ValueError):
        lines.append("دمای پردازنده در دسترس نیست")
    try:
        mem = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            mem[key] = int(value.strip().split()[0]) * 1024
        total, available = mem["MemTotal"], mem.get("MemAvailable", mem["MemFree"])
        used = total - available
        lines.append(f"رم: {used / 1024**3:.1f} از {total / 1024**3:.1f} گیگابایت، {used / total * 100:.0f} درصد مصرف")
    except (OSError, ValueError, KeyError, ZeroDivisionError):
        pass
    try:
        disk = shutil.disk_usage("/")
        lines.append(f"فضای دیسک: {disk.free / 1024**3:.1f} گیگابایت آزاد از {disk.total / 1024**3:.1f}")
    except OSError:
        pass
    try:
        seconds = float(Path("/proc/uptime").read_text().split()[0])
        hours = int(seconds // 3600)
        minutes = int(seconds % 3600 // 60)
        lines.append(f"مدت روشن بودن: {hours} ساعت و {minutes} دقیقه")
    except (OSError, ValueError, IndexError):
        pass
    host = socket.gethostname()
    ip = "نامشخص"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("1.1.1.1", 80))
            ip = probe.getsockname()[0]
    except OSError:
        try:
            ip = socket.gethostbyname(host)
        except OSError:
            pass
    lines.append(f"نام دستگاه: {host}، آی‌پی محلی: {ip}")
    return "وضعیت رزبری پای:\n" + "\n".join(lines)

def _internet_status() -> str:
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53)):
        try:
            with socket.create_connection((host, port), timeout=1.5):
                return "اینترنت وصله؛ ارتباط شبکه برقرار است."
        except OSError:
            continue
    return "به اینترنت دسترسی ندارم؛ اتصال شبکه را بررسی کن."

def _weather(city: str = "") -> str:
    city = city.strip() or os.environ.get("ADA_WEATHER_CITY", "Sanandaj")
    try:
        query = urllib.parse.urlencode({"name": city, "count": 1, "language": "fa", "format": "json"})
        request = urllib.request.Request(
            "https://geocoding-api.open-meteo.com/v1/search?" + query,
            headers={"User-Agent": "ADA-RaspberryPi/1.0"}
        )
        with urllib.request.urlopen(request, timeout=6) as response:
            places = json.loads(response.read().decode("utf-8")).get("results") or []
        if not places:
            return f"شهر «{city}» را پیدا نکردم."
        place = places[0]
        params = urllib.parse.urlencode({
            "latitude": place["latitude"], "longitude": place["longitude"],
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m",
            "timezone": "auto"
        })
        request = urllib.request.Request(
            "https://api.open-meteo.com/v1/forecast?" + params,
            headers={"User-Agent": "ADA-RaspberryPi/1.0"}
        )
        with urllib.request.urlopen(request, timeout=6) as response:
            current = json.loads(response.read().decode("utf-8")).get("current", {})
        descriptions = {
            0: "آسمان صاف", 1: "عمدتاً صاف", 2: "نیمه‌ابری", 3: "ابری",
            45: "مه‌آلود", 48: "مه یخ‌زده", 51: "نم‌نم باران", 53: "باران ریز",
            55: "باران ریز شدید", 61: "باران کم", 63: "باران", 65: "باران شدید",
            71: "برف کم", 73: "برف", 75: "برف شدید", 80: "رگبار پراکنده",
            81: "رگبار", 82: "رگبار شدید", 95: "رعدوبرق", 96: "رعدوبرق و تگرگ",
            99: "رعدوبرق و تگرگ شدید"
        }
        code = int(current.get("weather_code", -1))
        label = descriptions.get(code, "وضعیت نامشخص")
        return (f"آب‌وهوای {place.get('name', city)}: {label}. "
                f"دما {current.get('temperature_2m', 'نامشخص')} درجه، "
                f"دمای حسی {current.get('apparent_temperature', 'نامشخص')}، "
                f"رطوبت {current.get('relative_humidity_2m', 'نامشخص')} درصد، "
                f"سرعت باد {current.get('wind_speed_10m', 'نامشخص')} کیلومتر بر ساعت.")
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        return f"دریافت آب‌وهوا ناموفق بود؛ اینترنت یا سرویس هواشناسی در دسترس نیست. ({exc})"

def execute(text: str, profile_id: str | None = None) -> bool:
    command = normalize(text)
    verification_enabled = _settings.load_settings().get("speaker_verification_enabled", True)
    if verification_enabled:
        if _identity is None or not profile_id:
            return True
        permission = ("email_mark_read" if _features is not None
                      and getattr(_features, "_EMAIL_MARK_PENDING", False)
                      else _identity.required_permission(command))
        if not _identity.has_permission(profile_id, permission):
            return True
    print(f"آدا شنید: {text or 'صدای قابل تشخیص نبود'}")
    if command in EXIT:
        # Stop the independent MPV process before shutting down the assistant.
        if _features is not None:
            try:
                _features.stop_music()
            except Exception as exc:
                print(f"آدا: توقف موسیقی ناموفق بود: {exc}", file=sys.stderr)
        _respond("آدا: خداحافظ.")
        return False
    if _features is not None:
        feature_response = _features.handle(command, respond=_respond)
        if feature_response:
            _respond("آدا: " + feature_response)
            return True

    if command in OPEN_TERMINAL or (
        any(term in command for term in ("ترمینال", "خط فرمان", "terminal")) and
        any(verb in command for verb in ("باز کن", "بازکن", "بازکرد", "بگشا", "open"))
    ):
        names = ("x-terminal-emulator", "lxterminal", "xfce4-terminal",
                 "gnome-terminal", "konsole", "xterm")
        preferred = os.environ.get("ADA_TERMINAL")
        executable = shutil.which(preferred) if preferred else next(
            (shutil.which(name) for name in names if shutil.which(name)), None)
        if not executable:
            _respond("آدا: ترمینال گرافیکی پیدا نشد.")
        else:
            subprocess.Popen([executable], close_fds=True)
            _respond("آدا: ترمینال باز شد.")
        return True

    if any(key in command for key in ("وضعیت سیستم", "حال سیستم", "وضعیت رزبری", "مشخصات سیستم", "دمای cpu", "دمای پردازنده")):
        _respond(_system_status())
        return True

    if any(key in command for key in ("اینترنت", "اتصال شبکه", "پینگ")):
        _respond(_internet_status())
        return True

    if any(key in command for key in ("آب و هوا", "آب وهوا", "هوا چطوره", "وضعیت هوا", "هواشناسی", "دمای هوا")):
        city = ""
        for marker in ("آب و هوای", "آب وهوا", "هوای", "هواشناسی"):
            if marker in command:
                city = command.split(marker, 1)[1].strip()
                break
        _respond(_weather(city))
        return True

    if any(key in command for key in ("ساعت چنده", "ساعت الان", "زمان الان", "تاریخ امروز", "امروز چندمه")):
        now = datetime.datetime.now().astimezone()
        _respond("آدا: " + now.strftime("الان %H:%M است؛ تاریخ میلادی %Y/%m/%d، روز %A است."))
        return True

    if any(key in command for key in ("اسم دستگاه", "نام دستگاه", "مدل رزبری", "سیستم عامل", "نسخه سیستم")):
        _respond(f"آدا: دستگاه {platform.node()}، سیستم‌عامل {platform.system()} {platform.release()}، معماری {platform.machine()}، پایتون {platform.python_version()}.")
        return True

    if any(key in command for key in ("عدد تصادفی", "یه عدد", "یک عدد")):
        _respond(f"آدا: عدد شانسی تو {random.randint(1, 100)} است!")
        return True

    if any(key in command for key in ("تست صدا", "صدا رو تست کن", "صداتو تست کن")):
        _respond("آدا: سلام! صدای من با موتور آفلاین Tiny Ava فعال است.")
        return True

    if any(key in command for key in ("شوخی کن", "یه جوک", "جوک بگو")):
        jokes = (
            "چرا برنامه‌نویس‌ها طبیعت رو دوست دارن؟ چون پر از باگ‌های طبیعی‌ه!",
            "رزبری پای چرا هیچ‌وقت عصبانی نمی‌شه؟ چون همیشه خنک نگهش می‌دارن!",
            "به وای‌فای گفتم حالت چطوره؟ گفت وصلم، ولی رابطه‌مون ضعیفه!"
        )
        _respond("آدا: " + random.choice(jokes))
        return True

    if any(key in command for key in ("راهنما", "چه فرمان", "چه کارهایی", "بلدی")):
        _respond("آدا: فرمان‌ها: وضعیت سیستم، اینترنت، آب‌وهوا، ساعت و تاریخ، مشخصات دستگاه، عدد تصادفی، جوک، ترمینال؛ موسیقی پخش کن، آهنگ شاد یا غمگین، آهنگ خواننده یا نام مشخص، پلی‌لیست ماشین، مکث و ادامه، بعدی و قبلی، صدا کم و زیاد؛ کنترل آزمایشی شیشه‌ها و چراغ کابین؛ یادداشت و یادآوری؛ بررسی و جست‌وجوی ایمیل و علامت‌گذاری همه ایمیل‌های ورودی به‌عنوان خوانده‌شده با تأیید. برای جزئیات بگو راهنمای موسیقی یا راهنمای خودرو.")
        return True

    if command:
        _respond("آدا: این فرمان را هنوز بلد نیستم. بگو «راهنمای فرمان‌ها» تا فهرست را بگویم.")
    return True


def push_to_talk_main() -> int:
    missing = [str(p) for p in (MODEL, VAD, RECOGNIZER) if not p.exists()]
    if missing:
        print("آدا: نصب صوتی کامل نیست؛ ابتدا ./install-voice.sh را اجرا کن.")
        print("\n".join(missing)); return 2
    print(f"آدا آماده است. برای گفتن فرمان Enter بزن؛ ضبط هر نوبت {RECORD_SECONDS} ثانیه است.")
    print("برای پایان، پس از ضبط بگو «خروج».")
    while True:
        try: input("\n[Enter] شروع ضبط...")
        except (EOFError, KeyboardInterrupt):
            print("\nآدا: خداحافظ."); return 0
        profile = None
        with tempfile.TemporaryDirectory(prefix="ada-record-") as temp:
            wav_path = Path(temp) / "command.wav"
            if not record_audio(wav_path): continue
            try:
                text = transcribe(wav_path)
            except (subprocess.CalledProcessError, ValueError, OSError) as exc:
                print(f"آدا: خطا در تشخیص گفتار: {exc}"); continue
            if _identity is not None:
                try:
                    with wave.open(str(wav_path), "rb") as source:
                        rate = source.getframerate()
                        samples = array.array("h", source.readframes(source.getnframes()))
                    if sys.byteorder != "little":
                        samples.byteswap()
                    import numpy as np
                    profile = _identity.identify_audio(np.asarray(samples, dtype=np.float32) / 32768.0, rate)
                except Exception:
                    profile = None
        if profile is None:
            continue
        if not execute(text, profile.get("id")): return 0


def _word_texts(items) -> list[str]:
    if not isinstance(items, list):
        return []
    return [str(item.get("text", "")).strip()
            for item in items if isinstance(item, dict) and item.get("text")]

def _live_output_loop(process, stop_event: threading.Event,
                      audio_buffer: deque, audio_lock: threading.Lock,
                      wake_signal: threading.Event, asr_active: threading.Event,
                      command_listening: threading.Event,
                      source_changed: threading.Event) -> None:
    committed: list[str] = []
    partial: list[str] = []
    last_width = 0
    last_preview = ""
    wake_announced = False
    pending_wake_audio = _WakeAudioBuffer()

    def dispatch_recognized(text: str) -> None:
        command = normalize(text)

        # ASR may end a wake turn without emitting words. Keep the wake
        # event alive so the captured speaker audio can still be verified.
        # Classify explicit wake words and detector-only wake events alike.
        utterance_kind, command = _classify_utterance(command, wake_signal.is_set())
        is_wake = utterance_kind == "wake"
        if utterance_kind == "empty":
            return
        if not is_wake:
            # The capture loop owns the bounded command window. Ignore stale
            # recognizer output after that window has closed.
            if not command_listening.is_set():
                return
            # Consume the one-shot window even if speaker verification rejects.
            command_listening.clear()
        elif command:
            # A combined wake phrase + command completes this interaction.
            command_listening.clear()
            pending_wake_audio.clear()
        wake_signal.clear()

        with audio_lock:
            captured = b"".join(audio_buffer)
            audio_buffer.clear()
        if not captured:
            return

        if is_wake:
            hearing_check = (
                "صدای من" in command and
                any(word in command for word in ("شنو", "می شنوی", "می شنو", "می شنوم"))
            )
            if not command or command in ("سلام", "بیداری") or hearing_check:
                # A wake word alone is too short for reliable speaker
                # verification. Keep its audio and verify the next command
                # together with it; never execute that command before a match.
                pending_wake_audio.remember_wake(captured)
                command_listening.set()
                _play_wake_chime()
                return
        else:
            # Include the wake phrase so the speaker model gets enough speech
            # even when the user says only "ADA" before the command.
            captured = pending_wake_audio.combine_command(captured)

        # Verification can be disabled explicitly in the local settings panel.
        # When disabled, anyone within microphone range can issue commands.
        if not _settings.load_settings().get("speaker_verification_enabled", True):
            if not execute(command, None):
                stop_event.set()
            return
        if _identity is None:
            pending_wake_audio.clear()
            return
        try:
            import numpy as np
            samples = np.frombuffer(captured, dtype="<f4")
            frame = 640
            chunks = []
            for offset in range(0, samples.size - frame + 1, frame):
                part = samples[offset:offset + frame]
                if float(np.sqrt(np.mean(part * part))) >= 0.0015:
                    chunks.append(part)
            if not chunks:
                return
            speech = np.concatenate(chunks)[-int(6.0 * ASR_RATE):]
            profile = _identity.identify_audio(speech, ASR_RATE)
        except Exception as exc:
            print(f"ADA speaker recognition unavailable: {type(exc).__name__}", file=sys.stderr)
            return
        if profile is None:
            return

        if not execute(command, profile.get("id")):
            stop_event.set()

    for raw_line in process.stdout:
        if stop_event.is_set():
            break
        if source_changed.is_set():
            pending_wake_audio.clear()
            committed, partial = [], []
            source_changed.clear()
        line = (raw_line.decode("utf-8", errors="replace")
                if isinstance(raw_line, bytes) else raw_line)
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue

        if isinstance(payload, dict) and payload.get("type") == "turn_end":
            words = committed + partial
            text = " ".join(word for word in words if word).strip()
            if last_width:
                sys.stdout.write("\\r" + (" " * last_width) + "\\r")
                sys.stdout.flush()
            if text or wake_signal.is_set():
                dispatch_recognized(text)
            committed, partial, last_width, last_preview = [], [], 0, ""
            wake_announced = False
            asr_active.clear()
            continue

        events = payload if isinstance(payload, list) else [payload]
        for event in events:
            if not isinstance(event, dict):
                continue
            kind = event.get("type")
            if kind == "commit":
                committed.extend(_word_texts(event.get("words")))
                partial = []
            elif kind == "replace":
                committed = _word_texts(event.get("words"))
                partial = []
            elif kind == "partial":
                partial = (_word_texts(event.get("open")) +
                           _word_texts(event.get("tail")))

        # Never print partial transcripts: the utterance has not yet passed
        # speaker verification, and unknown voices must remain silent.

    if not stop_event.is_set() and (committed or partial):
        text = " ".join(committed + partial).strip()
        if text:
            dispatch_recognized(text)
    asr_active.clear()

def live_main() -> int:
    missing = [str(p) for p in (MODEL, VAD, LIVE_RECOGNIZER) if not p.exists()]
    if missing:
        print("آدا: نصب حالت زنده کامل نیست؛ ابتدا ./install-voice.sh را اجرا کن.")
        print("\n".join(missing))
        return 2

    initial_settings = _settings.load_settings()
    if not initial_settings.get("speaker_verification_enabled", True):
        print("آدا: تأیید هویت گوینده خاموش است؛ هر فردی که به میکروفون دسترسی داشته باشد می‌تواند فرمان بدهد.")
    elif _identity is None:
        print("آدا: ماژول تشخیص هویت در دسترس نیست؛ برای حفظ حریم خصوصی هیچ فرمانی اجرا نمی‌شود.")
    else:
        try:
            profiles = _identity.list_profiles()
            ready = [p for p in profiles if p.get("enabled") and p.get("embeddings")]
            if not ready:
                print("آدا: هنوز پروفایل صوتی آماده‌ای ثبت نشده؛ فرمان‌ها تا ثبت نمونه معتبر اجرا نمی‌شوند.")
                print("ساخت پروفایل: .venv/bin/python voice/identity.py add \"نام\" --permissions general")
        except Exception as exc:
            print(f"آدا: خواندن پروفایل‌ها ناموفق بود: {type(exc).__name__}")

    wake_model_path = (
        _openwakeword_backend.default_model_path()
        if _openwakeword_backend is not None else None
    )
    if wake_model_path is not None and wake_model_path.is_file():
        try:
            wake_detector = _openwakeword_backend.OpenWakeWordDetector(
                model_path=wake_model_path,
                threshold=initial_settings.get("openwakeword_threshold", 0.50),
            )
            print("آدا: موتور بیدارباش OpenWakeWord فعال است.")
        except Exception as exc:
            print("آدا: مدل OpenWakeWord موجود است اما بارگذاری آن ناموفق بود؛ اجرا متوقف شد.")
            print(f"جزئیات: {type(exc).__name__}: {exc}")
            return 2
    else:
        if _wakeword is None:
            print("آدا: هیچ موتور تشخیص بیدارباشی در دسترس نیست؛ اجرا متوقف شد.")
            return 2
        try:
            wake_detector = _wakeword.WakeWordDetector(
                threshold=initial_settings.get("wake_threshold", 0.80)
            )
            print("آدا: موتور بیدارباش نمونه‌ای فعلی فعال است؛ مدل OpenWakeWord نصب نشده.")
        except Exception as exc:
            print("آدا: هنوز نمونهٔ بیدارباش ثبت نشده یا قابل خواندن نیست.")
            print("برای ثبت: .venv/bin/python voice/wakeword.py enroll --seconds 7")
            print(f"جزئیات: {exc}")
            return 2

    recorder_path = shutil.which("pw-record")
    if not recorder_path:
        print("آدا: دستور pw-record پیدا نشد؛ بسته pipewire-bin را نصب کن.")
        return 2

    record_cmd = [
        recorder_path, "--raw", "--rate", str(ASR_RATE),
        "--channels", "1", "--format", "f32", "-"
    ]
    recognize_cmd = [str(LIVE_RECOGNIZER), str(MODEL), str(VAD)]

    try:
        recorder = subprocess.Popen(
            record_cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, bufsize=0
        )
        recognizer = subprocess.Popen(
            recognize_cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=None, bufsize=0
        )
    except OSError as exc:
        print(f"آدا: راه‌اندازی شنیدن زنده ناموفق بود: {exc}")
        return 2

    stop_event = threading.Event()
    audio_buffer = deque(maxlen=200)  # Up to 8 seconds for speaker verification
    audio_lock = threading.Lock()
    wake_signal = threading.Event()
    asr_active = threading.Event()
    command_listening = threading.Event()
    source_changed = threading.Event()
    command_wait_started = None
    command_timeout = float(initial_settings.get("wake_timeout", os.environ.get("ADA_WAKE_TIMEOUT", "12")) )
    last_capture_mode = None
    flow_debug = os.environ.get("ADA_FLOW_DEBUG", "0") == "1"
    preroll = deque(maxlen=40)  # 1.6 seconds; preserve the wake word and first command syllables
    output_thread = threading.Thread(
        target=_live_output_loop,
        args=(recognizer, stop_event, audio_buffer, audio_lock, wake_signal, asr_active,
              command_listening, source_changed), daemon=True
    )
    output_thread.start()

    _start_tts_worker()
    _phone_audio.start_server()
    print("آدا آماده است؛ شنوندهٔ «Hey Jarvis» فعال است. برای توقف Ctrl+C.")

    try:
        assert recorder.stdout is not None and recognizer.stdin is not None
        frame_bytes = 640 * 4  # 40 ms, mono float32 at 16 kHz (TinyASR live frame)
        last_phone_source = False
        while not stop_event.is_set():
            phone_source = _phone_audio.is_active()
            if phone_source:
                audio = _phone_audio.read_frame(timeout=0.08)
                if audio is None:
                    continue
            else:
                audio = recorder.stdout.read(frame_bytes)
            if not audio:
                break
            if phone_source != last_phone_source:
                # Never combine wake/command audio captured by two different microphones.
                preroll.clear()
                if hasattr(wake_detector, "reset"):
                    wake_detector.reset()
                else:
                    wake_detector.audio_history.clear()
                    wake_detector.cooldown_until = 0.0
                wake_signal.clear()
                asr_active.clear()
                command_listening.clear()
                command_wait_started = None
                source_changed.set()
                with audio_lock:
                    audio_buffer.clear()
                if flow_debug:
                    print("ADA flow: audio source -> " + ("phone" if phone_source else "raspberry-pi"), file=sys.stderr, flush=True)
                last_phone_source = phone_source
            # Idle mode runs only the lightweight local wake detector. TinyASR
            # receives silence until the wake word is found, then gets the
            # buffered pre-roll plus live audio for this single interaction.
            mode = _live_capture_mode(
                command_listening.is_set(), _TTS_ACTIVE.is_set(),
                0.0 if command_wait_started is None else time.monotonic() - command_wait_started,
                command_timeout,
            )
            if mode != last_capture_mode:
                if flow_debug:
                    print(f"ADA flow: capture mode -> {mode}", file=sys.stderr, flush=True)
                last_capture_mode = mode
            if mode == "mute":
                # Do not let ADA's own voice enter ASR or speaker verification.
                command_wait_started = None
                recognizer.stdin.write(bytes(frame_bytes))
                continue

            if mode == "command":
                if command_wait_started is None:
                    command_wait_started = time.monotonic()
                with audio_lock:
                    audio_buffer.append(audio)
                recognizer.stdin.write(audio)
                continue

            if command_listening.is_set():
                command_listening.clear()
            command_wait_started = None

            if not asr_active.is_set():
                preroll.append(audio)
                if wake_detector.process(audio):
                    wake_signal.set()
                    asr_active.set()
                    buffered = list(preroll)
                    with audio_lock:
                        audio_buffer.clear()
                        audio_buffer.extend(buffered)
                    for prior_frame in buffered:
                        recognizer.stdin.write(prior_frame)
                else:
                    recognizer.stdin.write(bytes(frame_bytes))
                continue

            with audio_lock:
                audio_buffer.append(audio)
            recognizer.stdin.write(audio)
    except KeyboardInterrupt:
        print("\nآدا: در حال توقف...")
    except (BrokenPipeError, OSError) as exc:
        if not stop_event.is_set():
            print(f"\nآدا: جریان صوتی قطع شد: {exc}")
    finally:
        stop_event.set()
        if recorder.poll() is None:
            recorder.terminate()
        try:
            recorder.wait(timeout=3)
        except subprocess.TimeoutExpired:
            recorder.kill()
            recorder.wait()
        if recorder.stdout:
            recorder.stdout.close()

        if recognizer.stdin and not recognizer.stdin.closed:
            recognizer.stdin.close()
        try:
            recognizer.wait(timeout=8)
        except subprocess.TimeoutExpired:
            recognizer.kill()
            recognizer.wait()
        output_thread.join(timeout=2)

    return 0

def main() -> int:
    if _features is not None:
        _features.start_background(_respond)
    if os.environ.get("ADA_PUSH_TO_TALK") == "1":
        return push_to_talk_main()
    return live_main()

if __name__ == "__main__":
    raise SystemExit(main())
