# ADA Assistant

A tiny, offline-first Persian command assistant for Linux and Raspberry Pi.

## Current MVP

- Accepts the Persian text command `ترمینال رو باز کن` (also `terminal ro baz kon`).
- Opens the first available terminal emulator in the current graphical desktop session.
- Does not execute shell commands or access the network.

> This first version uses typed input. Speech recognition (TinyASR), wake-word detection, and TTS are intentionally not included yet; they will be added as separate modules after the basic command flow is verified.

## Requirements

- Linux desktop session (Raspberry Pi OS Desktop, Debian, Ubuntu, etc.)
- Python 3.9+
- One supported terminal emulator: `x-terminal-emulator`, `lxterminal`, `xfce4-terminal`, `gnome-terminal`, `konsole`, or `xterm`

## Run

```bash
git clone https://github.com/herotux/ada-assistant.git
cd ada-assistant
python3 main.py
```

Type `ترمینال رو باز کن` and press Enter. Type `خروج` to quit ADA.

## Optional terminal selection

```bash
ADA_TERMINAL=lxterminal python3 main.py
```

## Notes

ADA only launches a terminal window. It does not type commands into it, run commands, or use `sudo`. Running over SSH without a graphical session will not open a local desktop terminal.

## License

MIT (see `LICENSE`).


## Offline voice input (Raspberry Pi)

The `feature/raspberry-pi-voice` branch includes continuous offline Persian/English recognition using PipeWire, TinyLID, Silero VAD, and TinyASR streaming sessions.

See [voice/README.md](voice/README.md) for installation and operation. Run `python3 voice.py` for continuous listening; use `ADA_PUSH_TO_TALK=1 python3 voice.py` only for the older timed-recording mode.
