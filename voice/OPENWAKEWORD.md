# OpenWakeWord for ADA (experimental)

ADA can use a custom OpenWakeWord ONNX classifier while keeping microphone capture,
ASR, speaker verification, command routing, and TTS on the Raspberry Pi.

## Important language limitation

The stock openWakeWord models are English-only. Do not use the stock "alexa" or
"hey jarvis" model as a substitute for the Persian wake word «آدا». ADA only
activates this backend when a custom model is installed.

## Train the Persian model

Use the local trainer project:
https://github.com/JeezLuis/wakeword-trainer

It exports a standard ONNX model compatible with openWakeWord and supports
multilingual Piper voices plus recordings from the target microphone. The trainer
requires Node.js 24+, about 4 GB of free disk, and several hours of CPU time for a
full model. It can run without a GPU.

Recommended training setup:
- Phrase: آدا
- Language: fa (if a Persian Piper voice is available in the trainer's voice list)
- Add near-miss negatives, especially «خمیر», «آقا», «آها», «سلام» and ordinary
  Persian sentences.
- Record approximately 30 natural takes of «آدا» and 20 negative utterances.
- Include samples recorded through the same phone microphone and room conditions
  used in normal operation.
- Review the trainer's false alarms/hour report before deploying the model.

If the trainer does not offer a Persian voice, do not silently choose an English
voice. Use recorded Persian positives and negatives, and verify the generated
dataset pronunciation before training.

## Install runtime on Raspberry Pi

Run from the ADA repository root:

```bash
.venv/bin/python -m pip install --no-deps "openwakeword==0.6.0"
.venv/bin/python -m pip install scipy scikit-learn tqdm requests
.venv/bin/python -c "from openwakeword.model import Model; print('OpenWakeWord runtime OK')"
```

The current ADA virtual environment already provides ONNX Runtime. If the import
check reports a missing dependency, install only the named missing package in
the same `.venv`; do not modify the system Python.

Copy the trained ONNX file to:

```text
~/.local/state/ada/wakeword/models/ada.onnx
```

Then restart ADA. It automatically selects OpenWakeWord when that file exists.
If it is absent, ADA continues to use the existing template detector. If the file
exists but cannot be loaded, startup stops with an explicit error rather than
silently falling back.

## Threshold

The OpenWakeWord threshold is independent of the legacy detector's threshold.
It defaults to 0.50 and can be changed in
`~/.config/ada/settings.json` using the key `openwakeword_threshold` (0.10–0.99).
Start with the threshold suggested by the trainer's evaluation report.

Set `ADA_WAKE_DEBUG=1` when launching ADA to print model scores. The backend
consumes 80 ms, 16 kHz, mono PCM frames internally; ADA's phone/Pi audio stream
remains unchanged.
