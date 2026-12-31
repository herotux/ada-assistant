#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

SOURCE_DIR="third_party/tinyasr"
MODEL_DIR="$SOURCE_DIR/models"
TTS_MODEL_DIR="third_party/tiny-ava"

echo "[1/7] Installing system dependencies..."
sudo apt-get update
sudo apt-get install -y build-essential curl git gzip alsa-utils pipewire-bin python3-venv mpv

echo "[2/7] Checking Rust toolchain..."
if ! command -v cargo >/dev/null 2>&1; then
    echo "Cargo is required. Install Rust 1.85 or newer, then rerun this script."
    exit 1
fi

CARGO_VERSION="$(cargo --version | awk '{print $2}')"
if [ "$(printf '%s\n' "1.85.0" "$CARGO_VERSION" | sort -V | head -n1)" != "1.85.0" ]; then
    echo "Rust/Cargo 1.85 or newer is required (found $CARGO_VERSION)."
    exit 1
fi

echo "[3/7] Checking TinyASR source..."
if [ ! -d "$SOURCE_DIR" ]; then
    mkdir -p third_party
    git clone --depth 1 --filter=blob:none --sparse \
        https://github.com/dkaraush/tinyasr.git "$SOURCE_DIR"
    git -C "$SOURCE_DIR" sparse-checkout set --cone include src
elif [ ! -f "$SOURCE_DIR/Cargo.toml" ] ||
     [ ! -f "$SOURCE_DIR/include/tinyasr.h" ] ||
     [ ! -f "$SOURCE_DIR/include/tinylid.h" ]; then
    echo "Existing TinyASR directory is incomplete. It was not modified."
    exit 1
fi

echo "[4/7] Downloading and extracting bilingual models..."
mkdir -p "$MODEL_DIR" build

download_model() {
    local name="$1"
    local compressed="$MODEL_DIR/$name.gz"
    local url="https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/$name.gz"

    if [ ! -s "$compressed" ]; then
        echo "Downloading $name.gz..."
        curl -fL --retry 3 "$url" -o "$compressed.tmp"
        mv "$compressed.tmp" "$compressed"
    fi

    gzip -t "$compressed"
    gzip -dkf "$compressed"
    if [ ! -s "$MODEL_DIR/$name" ]; then
        echo "Model extraction failed: $MODEL_DIR/$name"
        exit 1
    fi
}

download_model "en-fa.tzf"
download_model "silero_vad.onnx"
download_model "tinylid.bin"

echo "[5/7] Installing isolated Python TTS runtime..."
if [ ! -x ".venv/bin/python" ]; then
    python3 -m venv .venv
fi
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install --prefer-binary "numpy>=1.26,<3" "onnxruntime>=1.22,<2" "sherpa-onnx>=1.12,<2"

echo "[6/7] Downloading Tiny-Ava v2 and Persian G2P models..."
mkdir -p "$TTS_MODEL_DIR"
download_tts_asset() {
    local url="$1"
    local output="$2"
    local minimum="$3"
    if [ ! -s "$output" ] || [ "$(wc -c < "$output")" -lt "$minimum" ]; then
        echo "Downloading $(basename "$output")..."
        curl -fL --retry 3 "$url" -o "$output.tmp"
        if [ "$(wc -c < "$output.tmp")" -lt "$minimum" ]; then
            echo "Downloaded file is unexpectedly small: $output"
            rm -f "$output.tmp"
            exit 1
        fi
        mv "$output.tmp" "$output"
    fi
}
mkdir -p third_party/speaker-recognition
download_tts_asset \
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx" \
    "third_party/speaker-recognition/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx" 8000000
download_tts_asset \
    "https://raw.githubusercontent.com/mallahyari/tiny-ava/main/demo/assets/g2p/g2p_encoder.onnx" \
    "$TTS_MODEL_DIR/g2p_encoder.onnx" 3000000
download_tts_asset \
    "https://raw.githubusercontent.com/mallahyari/tiny-ava/main/demo/assets/g2p/g2p_decoder.onnx" \
    "$TTS_MODEL_DIR/g2p_decoder.onnx" 5000000
download_tts_asset \
    "https://huggingface.co/mehdi-hf/tiny-ava/resolve/main/onnx/tiny-ava-v2.onnx" \
    "$TTS_MODEL_DIR/tiny-ava-v2.onnx" 30000000
echo "Verifying Tiny-Ava v2 model..."
echo "ee49d4f51882cd7acbcd28ce7ace570e47897018d03db410b6b883bcc818bed2  $TTS_MODEL_DIR/tiny-ava-v2.onnx" | sha256sum -c -

echo "[7/7] Building ADA recognizer..."
cargo build \
    --manifest-path "$SOURCE_DIR/Cargo.toml" \
    --release \
    --features c-api

cc -O3 -std=c11 \
    -I "$SOURCE_DIR/include" \
    voice/recognize.c \
    "$SOURCE_DIR/target/release/libtinyasr.a" \
    -ldl -lpthread -lm \
    -o build/ada-recognize

cc -O3 -std=c11 \
    -I "$SOURCE_DIR/include" \
    voice/recognize_live.c \
    "$SOURCE_DIR/target/release/libtinyasr.a" \
    -ldl -lpthread -lm \
    -o build/ada-recognize-live

chmod +x voice.py
chmod +x install-voice.sh

echo
echo "ADA voice + Tiny-Ava TTS installation completed."
echo "Run: python3 voice.py (continuous offline listening)"
echo "Fallback: ADA_PUSH_TO_TALK=1 python3 voice.py"
