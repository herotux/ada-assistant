#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

SOURCE_DIR="third_party/tinyasr"
MODEL_DIR="$SOURCE_DIR/models"

echo "[1/5] Installing system dependencies..."
sudo apt-get update
sudo apt-get install -y build-essential curl git gzip alsa-utils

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

echo "[3/5] Checking existing TinyASR source..."
if [ ! -f "$SOURCE_DIR/Cargo.toml" ] ||
   [ ! -f "$SOURCE_DIR/include/tinyasr.h" ] ||
   [ ! -f "$SOURCE_DIR/include/tinylid.h" ]; then
    echo "TinyASR source is incomplete. This installer will not clone or replace it."
    exit 1
fi

echo "[4/5] Checking and extracting existing models..."
for file in en-fa.tzf.gz silero_vad.onnx.gz tinylid.bin.gz; do
    if [ ! -f "$MODEL_DIR/$file" ]; then
        echo "Missing model: $MODEL_DIR/$file"
        exit 1
    fi
    gzip -t "$MODEL_DIR/$file"
done

gzip -dkf "$MODEL_DIR/en-fa.tzf.gz"
gzip -dkf "$MODEL_DIR/silero_vad.onnx.gz"
gzip -dkf "$MODEL_DIR/tinylid.bin.gz"

for file in en-fa.tzf silero_vad.onnx tinylid.bin; do
    if [ ! -s "$MODEL_DIR/$file" ]; then
        echo "Extracted model is missing or empty: $MODEL_DIR/$file"
        exit 1
    fi
done

echo "[5/5] Building ADA recognizer..."
cargo build \
    --manifest-path "$SOURCE_DIR/Cargo.toml" \
    --release \
    --features c-api

mkdir -p build

cc -O3 -std=c11 \
    -I "$SOURCE_DIR/include" \
    voice/recognize.c \
    "$SOURCE_DIR/target/release/libtinyasr.a" \
    -ldl -lpthread -lm \
    -o build/ada-recognize

chmod +x voice.py
chmod +x install-voice.sh

echo
echo "ADA voice build completed."
echo "Run: python3 voice.py"
