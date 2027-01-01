# OpenWakeWord for ADA

ADA uses the pretrained **Hey Jarvis** ONNX wake-word model by default. The
model runs locally on the Raspberry Pi; wake-word detection does not require a
cloud connection after installation.

## Language limitation

The stock openWakeWord models are English-only. The active wake phrase is
**Hey Jarvis**, not the Persian word «آدا». The Persian custom-model training
configuration remains in the repository as an optional future experiment, but
it is not used by the installer or the default runtime.

## Installation

Run the main installer from the ADA repository root:

```bash
./install-voice.sh
```

The installer:
- installs openWakeWord 0.6.0 without pulling in its optional PyTorch/TensorFlow stack;
- installs the small Python dependencies needed for ONNX inference;
- downloads the Hey Jarvis ONNX model and OpenWakeWord feature assets;
- stores the active model at `~/.local/state/ada/wakeword/models/hey_jarvis_v0.1.onnx`;
- verifies that ONNX Runtime can load the model.

The existing isolated `.venv` is used. The system Python is not modified.

## Runtime behavior

ADA automatically selects OpenWakeWord when the installed model exists. If it
is absent, the existing local template detector remains available. If the
OpenWakeWord model exists but cannot be loaded, startup stops with an explicit
error rather than silently switching detectors.

The model consumes 80 ms, 16 kHz, mono PCM frames. Microphone capture, ASR,
speaker verification, command routing, and TTS remain unchanged.

## Threshold and diagnostics

The threshold defaults to 0.50 and can be changed in
`~/.config/ada/settings.json` using `openwakeword_threshold` (0.10–0.99).

Set `ADA_WAKE_DEBUG=1` when launching ADA to print model scores.

## Optional Persian model research

The repository retains `voice/ada-wakeword-training.json` as a starting point
for a possible future Persian model. Do not replace the working Hey Jarvis
model with an experimental Persian model unless its false-alarm rate and
real-microphone recognition have been evaluated.
