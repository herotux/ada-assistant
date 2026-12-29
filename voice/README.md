# ADA voice input (Raspberry Pi OS)

This optional module adds offline Persian speech recognition using TinyASR.

## Install

From the repository root run:

    chmod +x install-voice.sh
    ./install-voice.sh

The installer builds TinyASR natively on the Raspberry Pi and downloads the Persian
runtime model plus Silero VAD. The first build can take several minutes.

## Run

    python3 voice.py

Press Enter to record a five-second command. This is push-to-talk for the first
hardware test; wake-word and always-listening mode are later steps.

## Microphone selection

List ALSA capture devices:

    arecord -l
    arecord -L

Test the default microphone:

    arecord -D default -f S16_LE -r 16000 -c 1 -d 5 /tmp/ada-test.wav
    aplay /tmp/ada-test.wav

If the Bluetooth speaker exposes an HFP microphone and ALSA routes it, choose the
actual capture device shown by arecord:

    ADA_RECORD_DEVICE=DEVICE_NAME python3 voice.py

## Supported command

- ترمینال رو باز کن

Say خروج to stop ADA. Unknown speech is not executed as a shell command.

Audio is processed locally and not uploaded. The first version records five seconds
per press and has no wake word or continuous voice activity detection.

TinyASR is GPL-3.0-or-later. Review its license before redistributing a bundled
build; ADA's own license does not override TinyASR's license.
