#!/usr/bin/env python3
"""ADA push-to-talk voice commands for Raspberry Pi OS."""
from __future__ import annotations
import array, json, math, os, re, shutil, signal, struct, subprocess, tempfile, time, wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODEL_DIR = ROOT / "third_party/tinyasr/models"
MODEL = MODEL_DIR / "en-fa.tzf"
VAD = MODEL_DIR / "silero_vad.onnx"
LID = MODEL_DIR / "tinylid.bin"
RECOGNIZER = ROOT / "build/ada-recognize"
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

def execute(text: str) -> bool:
    command = normalize(text)
    print(f"آدا شنید: {text or 'صدای قابل تشخیص نبود'}")
    if command in EXIT:
        print("آدا: خداحافظ.")
        return False
    if (command in OPEN_TERMINAL or
            (("ترمینال" in command or "خط فرمان" in command) and
             ("باز کن" in command or "بازکن" in command))):
        names = ("x-terminal-emulator", "lxterminal", "xfce4-terminal",
                 "gnome-terminal", "konsole", "xterm")
        preferred = os.environ.get("ADA_TERMINAL")
        executable = shutil.which(preferred) if preferred else next(
            (shutil.which(name) for name in names if shutil.which(name)), None)
        if not executable: print("آدا: ترمینال گرافیکی پیدا نشد.")
        else:
            subprocess.Popen([executable], close_fds=True)
            print("آدا: ترمینال باز شد.")
    elif command:
        print("آدا: این فرمان هنوز تعریف نشده است.")
    return True

def main() -> int:
    missing = [str(p) for p in (MODEL, VAD, LID, RECOGNIZER) if not p.exists()]
    if missing:
        print("آدا: نصب صوتی کامل نیست؛ ابتدا ./install-voice.sh را اجرا کن.")
        print("\n".join(missing)); return 2
    print(f"آدا آماده است. برای گفتن فرمان Enter بزن؛ ضبط هر نوبت {RECORD_SECONDS} ثانیه است.")
    print("برای پایان، پس از ضبط بگو «خروج».")
    while True:
        try: input("\n[Enter] شروع ضبط...")
        except (EOFError, KeyboardInterrupt):
            print("\nآدا: خداحافظ."); return 0
        with tempfile.TemporaryDirectory(prefix="ada-record-") as temp:
            wav_path = Path(temp) / "command.wav"
            if not record_audio(wav_path): continue
            try: text = transcribe(wav_path)
            except (subprocess.CalledProcessError, ValueError, OSError) as exc:
                print(f"آدا: خطا در تشخیص گفتار: {exc}"); continue
        if not execute(text): return 0

if __name__ == "__main__":
    raise SystemExit(main())
