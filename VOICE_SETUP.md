# ADA Assistant

A tiny, offline-first Persian command assistant for Linux and Raspberry Pi.

## Current MVP

- Accepts the Persian text command `ترمینال رو باز کن` (also `terminal ro baz kon`).
- Opens the first available terminal emulator in the current graphical desktop session.
- Does not execute shell commands or access the network.

> The base MVP uses typed input. The Raspberry Pi voice branch now includes an optional continuous, offline speech-recognition module; wake-word detection and TTS are still separate future features.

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


## Voice commands on Raspberry Pi OS

A Raspberry Pi voice module is available on the `feature/raspberry-pi-voice` branch.
It uses PipeWire live audio, TinyLID, Silero VAD, and TinyASR streaming sessions for continuous offline Persian/English recognition. The older timed push-to-talk mode remains available as a fallback.

See [voice/README.md](voice/README.md) for setup and microphone configuration.
