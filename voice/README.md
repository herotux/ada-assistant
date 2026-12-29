# ADA voice input (Raspberry Pi OS)

This optional module provides offline Persian and English speech recognition
using TinyLID for language detection and TinyASR for transcription.

## Install

From the repository root run:

    chmod +x install-voice.sh
    ./install-voice.sh

The installer:
- Installs the native build and ALSA dependencies.
- Fetches TinyASR source only when the local source directory is absent.
- Downloads the bilingual ASR model, Silero VAD, and TinyLID models when absent.
- Keeps compressed model archives and extracts the runtime files beside them.
- Builds the native recognizer locally on the Raspberry Pi.

The first build can take several minutes. Internet access is needed for the initial
source/model download; recognition itself runs locally.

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

TinyLID chooses between Persian (fa) and English (en) before TinyASR runs.
If its confidence is below the configurable threshold, the recognizer returns no
transcription and ADA does not execute a command.

The default threshold is 0.50. It can be adjusted for testing:

    ADA_LID_MIN_CONFIDENCE=0.60 python3 voice.py

Audio and recognition stay local; audio is not uploaded. The first version records
five seconds per press and has no wake word or continuous listening.

Review the TinyASR and model licenses before redistributing source or model files.
