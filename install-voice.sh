#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

SOURCE_DIR="third_party/tinyasr"
MODEL_DIR="$SOURCE_DIR/models"

echo "[1/5] Installing system dependencies..."
sudo apt-get update
sudo apt-get install -y build-essential curl git gzip alsa-utils pipewire-bin

echo "[2/5] Checking Rust toolchain..."
if ! command -v cargo >/dev/null 2>&1; then
    echo "Cargo is required. Install Rust 1.85 or newer, then rerun this script."
    exit 1
fi

CARGO_VERSION="$(cargo --version | awk '{print $2}')"
if [ "$(printf '%s\n' "1.85.0" "$CARGO_VERSION" | sort -V | head -n1)" != "1.85.0" ]; then
    echo "Rust/Cargo 1.85 or newer is required (found $CARGO_VERSION)."
    exit 1
fi

echo "[3/5] Checking TinyASR source..."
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

echo "[4/5] Downloading and extracting bilingual models..."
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

echo "[5/5] Building ADA recognizer..."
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
echo "ADA voice build completed."
echo "Run: python3 voice.py (continuous offline listening)"
echo "Fallback: ADA_PUSH_TO_TALK=1 python3 voice.py"
