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

ADA includes a starting configuration at
`voice/ada-wakeword-training.json`. Copy it to the trainer's
`configs/ada_fa.json` file. It uses Persian near-miss negatives such as «خمیر»,
«آقا» and «آها», ordinary Persian sentences, and available Piper Farsi voice IDs.
The trainer supports local ONNX export, user recordings, and noisy-room
augmentation. It requires Node.js 24+, about 4 GB of free disk, and several hours
of CPU time for a full model; no GPU or cloud account is required.

On the training computer:

```bash
git clone https://github.com/JeezLuis/wakeword-trainer.git
cd wakeword-trainer
npm install
npm run setup
```

Copy ADA's config into `configs/ada_fa.json`, then run:

```bash
npm run generate -- --config configs/ada_fa.json
npm run features -- --config configs/ada_fa.json
npm run train -- --config configs/ada_fa.json
```

Before a full training run, use the trainer UI (`npm start`) to listen to the
Persian Piper pronunciations and confirm that «آدا» sounds natural. If one of
the configured Persian voices is unavailable, remove that voice from the config
or use recorded Persian samples; never substitute an English voice. Record
approximately 30 natural takes of «آدا» and 20 negative utterances through the
same phone microphone and room conditions used in normal operation.

Review the generated false-alarms-per-hour report. Add every false-triggering
word (especially «خمیر») to the adversarial list and retrain if needed. Do not
deploy a model that still activates on ordinary Persian speech.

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
