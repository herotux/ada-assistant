#!/usr/bin/env python3
"""ADA always-listening, offline voice commands for Raspberry Pi OS."""
from __future__ import annotations
import array, json, math, os, re, shutil, signal, struct, subprocess, tempfile, time, wave, threading, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODEL_DIR = ROOT / "third_party/tinyasr/models"
MODEL = MODEL_DIR / "en-fa.tzf"
VAD = MODEL_DIR / "silero_vad.onnx"
LID = MODEL_DIR / "tinylid.bin"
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
    terminal_requested = any(term in command for term in
                             ("ترمینال", "خط فرمان", "terminal"))
    open_requested = any(verb in command for verb in
                         ("باز کن", "بازکن", "بازکرد", "بگشا", "open"))
    if (command in OPEN_TERMINAL or (terminal_requested and open_requested)):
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

def push_to_talk_main() -> int:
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


def _word_texts(items) -> list[str]:
    if not isinstance(items, list):
        return []
    return [str(item.get("text", "")).strip()
            for item in items if isinstance(item, dict) and item.get("text")]

def _live_output_loop(process, stop_event: threading.Event) -> None:
    committed: list[str] = []
    partial: list[str] = []
    last_width = 0

    for raw_line in process.stdout:
        if stop_event.is_set():
            break
        line = (raw_line.decode("utf-8", errors="replace")
                if isinstance(raw_line, bytes) else raw_line)
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue

        if isinstance(payload, dict) and payload.get("type") == "turn_end":
            words = committed + partial
            text = " ".join(word for word in words if word).strip()
            sys.stdout.write("\r" + (" " * last_width) + "\r")
            sys.stdout.flush()
            if text and not execute(text):
                stop_event.set()
            committed, partial, last_width = [], [], 0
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

        preview = " ".join(committed + partial).strip()
        if preview:
            shown = "آدا می‌شنود: " + preview
            sys.stdout.write("\r" + shown + (" " * max(0, last_width - len(shown))))
            sys.stdout.flush()
            last_width = len(shown)

    if not stop_event.is_set() and (committed or partial):
        text = " ".join(committed + partial).strip()
        if text:
            sys.stdout.write("\n")
            execute(text)

def live_main() -> int:
    missing = [str(p) for p in (MODEL, VAD, LID, LIVE_RECOGNIZER) if not p.exists()]
    if missing:
        print("آدا: نصب حالت زنده کامل نیست؛ ابتدا ./install-voice.sh را اجرا کن.")
        print("\n".join(missing))
        return 2

    recorder_path = shutil.which("pw-record")
    if not recorder_path:
        print("آدا: دستور pw-record پیدا نشد؛ بسته pipewire-bin را نصب کن.")
        return 2

    record_cmd = [
        recorder_path, "--raw", "--rate", str(ASR_RATE),
        "--channels", "1", "--format", "f32", "-"
    ]
    recognize_cmd = [str(LIVE_RECOGNIZER), str(MODEL), str(VAD), str(LID)]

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
    output_thread = threading.Thread(
        target=_live_output_loop, args=(recognizer, stop_event), daemon=True
    )
    output_thread.start()

    print("آدا آماده است؛ پیوسته گوش می‌دهد. برای توقف Ctrl+C یا بگو «خروج».")

    try:
        assert recorder.stdout is not None and recognizer.stdin is not None
        frame_bytes = 640 * 4  # 40 ms, mono float32 at 16 kHz (TinyASR live frame)
        while not stop_event.is_set():
            audio = recorder.stdout.read(frame_bytes)
            if not audio:
                break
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
    if os.environ.get("ADA_PUSH_TO_TALK") == "1":
        return push_to_talk_main()
    return live_main()

if __name__ == "__main__":
    raise SystemExit(main())
